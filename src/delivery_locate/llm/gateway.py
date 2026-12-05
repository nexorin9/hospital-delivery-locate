"""单一 ModelGateway：OpenAI-compatible 一种协议，配置全环境变量化。

业务层只调本网关，不直接依赖任何厂商 SDK。请求体只包含候选集与地址原话；
响应解包走 llm/parsing.py 容错链；超时/5xx 指数退避 ≤2 次，仍失败即降级
（model_available=false）。每次调用留可反查的审计元数据（call_id 单调递增）。
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from ..config import Config
from ..errors import ErrorCode
from ..models import ModelMeta
from .parsing import ParseResult, tolerant_parse

_PROVIDER_SDK_TOKENS = ("openai.", "anthropic.", "langchain", "llama_index")


class ModelUnreachable(RuntimeError):
    """模型不可达（重试耗尽）。"""

    def __init__(self, reason: str):
        self.reason = reason
        self.code = ErrorCode.MODEL_UNREACHABLE.value
        super().__init__(f"{self.code}: {reason}")


@dataclass
class CallRecord:
    """一次模型调用的完整审计记录。"""

    call_id: str
    model: str
    base_url: str
    elapsed_ms: int
    candidate_count: int
    degraded: bool
    parse_level: str
    input_hash: str
    error_code: str = ""


class CallLog:
    """调用记录：内存 + 可选 jsonl 落盘；call_id 单调可排序、不重复。"""

    def __init__(self, jsonl_path: str | Path | None = None):
        self.records: list[CallRecord] = []
        self._seq = 0
        self._lock = threading.Lock()
        self.jsonl_path = Path(jsonl_path) if jsonl_path else None

    def next_id(self) -> str:
        with self._lock:
            self._seq += 1
        return f"CALL-{self._seq:06d}"

    def add(self, record: CallRecord) -> None:
        with self._lock:
            self.records.append(record)
            if self.jsonl_path:
                self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
                with self.jsonl_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record.__dict__, ensure_ascii=False) + "\n")

    def find(self, call_id: str) -> CallRecord | None:
        return next((r for r in self.records if r.call_id == call_id), None)


def input_digest(candidates: list[str], text: str) -> str:
    raw = json.dumps({"c": sorted(candidates), "t": text}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_prompt(candidates: list[str], text: str, terms: list[str] | None = None) -> str:
    """受控 prompt：候选集以 ID 列表呈现，只让模型从里面选。"""
    lines = [
        "你是院内配送地点指派助手。只能从下面的候选位置码里选出与描述匹配的码。",
        "候选位置码（ID 列表）：" + "、".join(candidates),
        "地址原话：" + text,
    ]
    if terms:
        lines.append("已抽取术语：" + "、".join(terms))
    lines.append('输出格式：<answer>["位置码"]</answer>；无唯一解时输出 <answer>[]</answer>。')
    return "\n".join(lines)


class ModelGateway:
    """OpenAI-compatible 单一网关。"""

    def __init__(self, config: Config, client: httpx.Client | None = None,
                 call_log: CallLog | None = None):
        self.config = config
        self._client = client
        self.call_log = call_log or CallLog()
        self.model_available = True
        self.degrade_reason = ""

    @property
    def base_url(self) -> str:
        return self.config.get("LLM_BASE_URL", "").rstrip("/")

    @property
    def model(self) -> str:
        return self.config.get("LLM_MODEL", "")

    @property
    def timeout(self) -> float:
        raw = self.config.get("LLM_TIMEOUT_S", "30")
        try:
            return float(raw)
        except ValueError:
            return 30.0

    @property
    def max_retries(self) -> int:
        raw = self.config.get("LLM_MAX_RETRIES", "2")
        try:
            return max(0, int(raw))
        except ValueError:
            return 2

    def _request(self, messages: list[dict], structured: bool) -> httpx.Response:
        url = self.base_url + "/chat/completions"
        api_key = self.config.get("LLM_API_KEY", "")
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body: dict = {"model": self.model, "messages": messages}
        if structured:
            body["response_format"] = {"type": "json_object"}
        client = self._client or httpx.Client(timeout=self.timeout)
        return client.post(url, json=body, headers=headers, timeout=self.timeout)

    def assign(
        self, candidates: list[str], text: str, terms: list[str] | None = None
    ) -> ParseResult:
        """发起一次候选集内指派；返回容错解析结果。

        超时/5xx 指数退避重试 ≤2 次，耗尽则记录降级并返回拒答 ParseResult
        （错误码 MODEL_UNREACHABLE），调用方据此进入降级语义。
        """
        prompt = build_prompt(candidates, text, terms)
        digest = input_digest(candidates, text)
        messages = [{"role": "user", "content": prompt}]
        call_id = self.call_log.next_id()
        start = time.monotonic()
        last_error = ""
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._request(messages, structured=True)
                if resp.status_code == 429:
                    last_error = "429 限流"
                elif resp.status_code >= 500:
                    last_error = f"{resp.status_code} 服务端错误"
                elif resp.status_code >= 400:
                    last_error = f"{resp.status_code} 客户端错误"
                else:
                    data = resp.json()
                    raw = data["choices"][0]["message"]["content"]
                    parsed = tolerant_parse(raw, set(candidates))
                    elapsed = int((time.monotonic() - start) * 1000)
                    self.call_log.add(CallRecord(
                        call_id=call_id, model=self.model, base_url=self.base_url,
                        elapsed_ms=elapsed, candidate_count=len(candidates),
                        degraded=False, parse_level=parsed.level, input_hash=digest,
                        error_code=parsed.error_code,
                    ))
                    self.model_available = True
                    return parsed
            except (httpx.TimeoutException, httpx.TransportError, ValueError,
                    KeyError, IndexError, TypeError) as exc:
                # 替身/模型返回缺 choices、choices 为空、非 JSON 都归为不可解析，重试后降级。
                last_error = f"{type(exc).__name__}: {exc}"
            if attempt < self.max_retries:
                time.sleep(0.01 * (2 ** attempt))  # 指数退避

        # 重试耗尽 → 降级
        self.model_available = False
        self.degrade_reason = last_error
        elapsed = int((time.monotonic() - start) * 1000)
        self.call_log.add(CallRecord(
            call_id=call_id, model=self.model, base_url=self.base_url,
            elapsed_ms=elapsed, candidate_count=len(candidates),
            degraded=True, parse_level="L4_reject", input_hash=digest,
            error_code=ErrorCode.MODEL_UNREACHABLE.value,
        ))
        return ParseResult(level="L4_reject", ok=False,
                           error_code=ErrorCode.MODEL_UNREACHABLE.value)

    def meta_for(self, call_id: str, candidate_count: int = 0,
                 parse_level: str = "") -> ModelMeta:
        """从调用记录生成挂到 Assignment 的元数据；找不到记录给空壳不抛异常。"""
        rec = self.call_log.find(call_id)
        if rec is None:
            return ModelMeta(call_id=call_id, model=self.model,
                             candidate_count=candidate_count, parse_level=parse_level)
        return ModelMeta(
            call_id=rec.call_id, model=rec.model, base_url=rec.base_url,
            elapsed_ms=rec.elapsed_ms, candidate_count=rec.candidate_count,
            degraded=rec.degraded, parse_level=rec.parse_level,
            input_hash=rec.input_hash,
        )


def assert_no_vendor_sdk(source_text: str) -> bool:
    """静态护栏：源码中不得出现厂商 SDK 导入。"""
    for line in source_text.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("import ") or stripped.startswith("from ")):
            continue
        if any(tok in stripped for tok in _PROVIDER_SDK_TOKENS):
            return False
    return True
