"""T41-T43 写回：body 无 name / 幂等台账 / 未确认跳过 / 422·5xx 转 pending。"""

from __future__ import annotations

import httpx
import pytest

from delivery_locate.config import load_config
from delivery_locate.errors import ErrorCode
from delivery_locate.writeback.client import (
    RoutesClient, assert_no_name, build_route_body,
)
from delivery_locate.writeback.ledger import Ledger, idempotency_key
from delivery_locate.writeback.states import (
    assert_commit_allowed, filter_confirmable, next_state_on_failure,
)

START = {"code": "DEPT-SURG-2", "quote_span": {"start": 0, "end": 3}, "state": "confirmed"}
END = {"code": "DEPT-NUTR", "quote_span": {"start": 5, "end": 8}, "state": "confirmed"}


def _body():
    return build_route_body(START, END, "O-1", "V1", "worker-001", "2026-11-19T10:00:00")


def test_幂等键公式():
    assert idempotency_key("O-1", "A", "B") == idempotency_key("O-1", "A", "B")
    assert idempotency_key("O-1", "A", "B") != idempotency_key("O-1", "A", "C")


def test_body权威绑定护栏():
    body = _body()
    assert_no_name(body)  # 不抛即通过
    assert "start_code" in body and "name" not in body
    with pytest.raises(AssertionError):
        assert_no_name({**body, "start_name": "外科楼"})
    with pytest.raises(AssertionError):
        assert_no_name({**body, "start_code": "外科楼"})


def test_台账同批两次第二次零请求回执复用(tmp_path):
    ledger = Ledger(tmp_path / "ledger.sqlite")
    seen = {"n": 0}
    def handler(req):
        seen["n"] += 1
        return httpx.Response(200, json={"route_no": "R-1", "accepted_at": "2026-11-19T10:00:01"})
    cfg = load_config(env={"DELIVERY_BASE_URL": "http://d", "DELIVERY_API_TOKEN": "t"})
    client = RoutesClient(cfg, ledger, client=httpx.Client(transport=httpx.MockTransport(handler)))
    r1 = client.write(_body())
    r2 = client.write(_body())
    assert r1.action == "written_back" and r2.action == "reused"
    assert seen["n"] == 1 and r2.route_no == r1.route_no


def test_台账可从审计json重建(tmp_path):
    import json
    ledger = Ledger(tmp_path / "ledger.sqlite")
    key = idempotency_key("O-1", "DEPT-SURG-2", "DEPT-NUTR")
    audit = tmp_path / "审计.json"
    audit.write_text(json.dumps({"assignments": [
        {"idempotency_key": key, "order_no": "O-1", "route_no": "R-9", "tree_version": "V1"}
    ]}), encoding="utf-8")
    assert ledger.rebuild_from_audit(audit) == 1
    assert ledger.lookup(key) == "R-9"


def test_未确认行零写回():
    rows = [
        {"order_no": "O-1", "confirmed": True, "confirmed_by": "w1", "confirmed_at": "t", "state": "confirmed"},
        {"order_no": "O-2", "confirmed": False, "state": "assigned"},
        {"order_no": "O-3", "confirmed": True, "confirmed_by": "", "confirmed_at": "t", "state": "assigned"},
    ]
    accepted, skipped = filter_confirmable(rows)
    assert len(accepted) == 1 and len(skipped) == 2
    assert all(s["skip_reason"] == ErrorCode.CONFIRM_MISSING.value for s in skipped)


@pytest.mark.parametrize("status,code", [
    (422, ErrorCode.WB_VERSION_422.value),
    (503, ErrorCode.WB_RETRY_EXHAUSTED.value),
])
def test_422与5xx转pending(tmp_path, status, code):
    ledger = Ledger(tmp_path / "l.sqlite")
    cfg = load_config(env={"DELIVERY_BASE_URL": "http://d", "DELIVERY_API_TOKEN": "t"})
    client = RoutesClient(cfg, ledger, client=httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(status, json={}))))
    r = client.write(_body())
    assert r.ok is False and r.action == "pending_writeback" and r.error_code == code
    assert next_state_on_failure(code) == "pending_writeback"


def test_409复用回执(tmp_path):
    ledger = Ledger(tmp_path / "l.sqlite")
    cfg = load_config(env={"DELIVERY_BASE_URL": "http://d", "DELIVERY_API_TOKEN": "t"})
    client = RoutesClient(cfg, ledger, client=httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(409, json={"route_no": "R-EXIST"}))))
    r = client.write(_body())
    assert r.ok is True and r.reused is True and r.route_no == "R-EXIST"


def test_降级态commit拒绝():
    with pytest.raises(PermissionError) as exc:
        assert_commit_allowed(False)
    assert ErrorCode.MODEL_UNREACHABLE.value in str(exc.value)
