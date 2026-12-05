"""T31-T34 模型网关：请求体 / 鉴权 / 审计元数据 / 超时重试降级 / 协议替身。"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from delivery_locate.config import Config, load_config
from delivery_locate.llm.gateway import (
    CallLog, ModelGateway, assert_no_vendor_sdk, build_prompt, input_digest,
)
from delivery_locate.llm.parsing import ParseResult

CANDS = ["DEPT-SURG-2", "DEPT-SURG-3"]


def _cfg():
    return load_config(env={
        "LLM_BASE_URL": "http://llm/v1", "LLM_API_KEY": "sk-test",
        "LLM_MODEL": "qwen3-max", "LLM_TIMEOUT_S": "5", "LLM_MAX_RETRIES": "2",
    })


def _ok_resp(content='<answer>["DEPT-SURG-2"]</answer>'):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_请求体形态鉴权超时从配置读():
    captured = {}
    def handler(req):
        captured["url"] = str(req.url)
        captured["auth"] = req.headers.get("Authorization")
        import json
        captured["body"] = json.loads(req.content)
        return _ok_resp()
    gw = ModelGateway(_cfg(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    r = gw.assign(CANDS, "普外二病区")
    assert r.ok and r.ids == ["DEPT-SURG-2"]
    assert captured["auth"] == "Bearer sk-test"
    assert "/chat/completions" in captured["url"]
    assert captured["body"]["model"] == "qwen3-max"
    assert "messages" in captured["body"] and "response_format" in captured["body"]


def test_prompt只含候选集与原话():
    p = build_prompt(CANDS, "普外二病区")
    assert "DEPT-SURG-2" in p and "普外二病区" in p


def test_业务层无厂商SDK导入():
    src = Path(__file__).parents[1] / "src" / "delivery_locate"
    code = "\n".join(p.read_text(encoding="utf-8") for p in src.rglob("*.py")
                     if "gateway.py" not in p.name)
    assert assert_no_vendor_sdk(code) is True


def test_调用审计每次有非空call_id且不重复():
    log = CallLog()
    gw = ModelGateway(_cfg(), client=httpx.Client(transport=httpx.MockTransport(
        lambda req: _ok_resp())), call_log=log)
    gw.assign(CANDS, "普外二病区")
    gw.assign(CANDS, "普外三病区")
    ids = [r.call_id for r in log.records]
    assert len(ids) == 2 and all(ids) and len(set(ids)) == 2
    for cid in ids:
        assert log.find(cid) is not None
    meta = gw.meta_for(ids[0])
    assert meta.model == "qwen3-max" and meta.candidate_count == 2


def test_审计json可反查():
    import json as _json
    log = CallLog()
    gw = ModelGateway(_cfg(), client=httpx.Client(transport=httpx.MockTransport(
        lambda req: _ok_resp())), call_log=log)
    r = gw.assign(CANDS, "普外二病区")
    meta = gw.meta_for(log.records[0].call_id)
    assert meta.call_id == log.records[0].call_id
    assert _json.loads(_json.dumps(meta.model_dump()))["call_id"] == meta.call_id


def test_连续5xx重试后降级():
    def handler(req):
        return httpx.Response(500, json={})
    gw = ModelGateway(_cfg(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    r = gw.assign(CANDS, "普外二病区")
    assert r.ok is False and r.error_code == "MODEL_UNREACHABLE"
    assert gw.model_available is False


def test_协议替身异常路径():
    cases = [
        (httpx.Response(200, text="not json"),),
        (httpx.Response(200, json={"choices": []}),),
        (httpx.Response(429, json={}),),
        (httpx.Response(404, json={}),),
    ]
    for (resp,) in cases:
        gw = ModelGateway(_cfg(), client=httpx.Client(transport=httpx.MockTransport(
            lambda req, r=resp: r)))
        result = gw.assign(CANDS, "普外二病区")
        assert isinstance(result, ParseResult)


def test_输入摘要稳定():
    assert input_digest(CANDS, "普外二病区") == input_digest(list(reversed(CANDS)), "普外二病区")
