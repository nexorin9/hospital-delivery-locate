"""同构容错解析链（判定引擎 11/17）。

源产品 analyse_agent.py `_tokenise` 的四级链：answer 段切分 → JSON 抢救 →
引号项逐项回退 → 失败即拒答。解析失败不抛到批处理外，改为结构化拒答结果，
保证 60 单跑不完白跑的情况不发生。

解析层级（写进审计 model_meta.parse_level）：
L1_answer / L2_json / L3_quotes / L4_reject
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

ANSWER_RE = re.compile(r"<answer>(.*?)</answer>", re.DOTALL | re.IGNORECASE)
QUOTE_RE = re.compile(r'"([^"]+)"')


class StructuredError(ValueError):
    """解析失败（不抛到批处理外，调用方转结构化拒答）。"""


@dataclass
class ParseResult:
    ids: list[str] = field(default_factory=list)
    level: str = "L4_reject"
    ok: bool = False
    error_code: str = ""


def _l1_answer(raw: str) -> str | None:
    m = ANSWER_RE.search(raw or "")
    return m.group(1).strip() if m else None


def _parse_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        try:
            loaded = json.loads(value)
            if isinstance(loaded, list):
                return [str(v).strip() for v in loaded if str(v).strip()]
        except (ValueError, TypeError):
            pass
    return []


def tolerant_parse(raw: str, valid_ids: set[str] | None = None) -> ParseResult:
    """四级容错解析；返回结构化结果，永不抛异常到批处理外。

    ``valid_ids`` 若提供，越界 ID 会被过滤掉（受限候选集硬边界）。
    """
    def clean(ids: list[str]) -> list[str]:
        out = []
        for item in ids:
            v = item.strip()
            if not v:
                continue
            if valid_ids is not None and v not in valid_ids:
                continue
            if v not in out:
                out.append(v)
        return out

    # L1：<answer> 段
    answer = _l1_answer(raw)
    if answer is not None:
        # L2：段内 JSON / 数组抢救
        for candidate in (answer, f"[{answer}]"):
            try:
                loaded = json.loads(candidate)
            except (ValueError, TypeError):
                continue
            ids = clean(_parse_list(loaded))
            if ids:
                return ParseResult(ids=ids, level="L2_json", ok=True)
        # L3：引号项逐项捞
        quoted = QUOTE_RE.findall(answer)
        ids = clean(quoted)
        if ids:
            return ParseResult(ids=ids, level="L3_quotes", ok=True)
        if answer:
            # answer 段存在但为空/无合法项 → 拒答
            return ParseResult(level="L4_reject", ok=False, error_code="REASON_EMPTY_ANSWER")
        return ParseResult(level="L4_reject", ok=False, error_code="REASON_EMPTY_ANSWER")

    # 无 answer 段：整段再试一次 JSON / 引号，仍失败即拒答
    try:
        loaded = json.loads(raw)
        ids = clean(_parse_list(loaded))
        if ids:
            return ParseResult(ids=ids, level="L2_json", ok=True)
    except (ValueError, TypeError):
        pass
    ids = clean(QUOTE_RE.findall(raw or ""))
    if ids:
        return ParseResult(ids=ids, level="L3_quotes", ok=True)
    return ParseResult(level="L4_reject", ok=False, error_code="REASON_PARSE_FAILED")
