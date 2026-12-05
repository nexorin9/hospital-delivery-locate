"""写回客户端（T41）：POST /api/v1/routes，只写位置码不写 name。

body 含 order_no / start_code / end_code / start_quote_span / end_quote_span /
tree_version / assign_state / confirmed_by / confirmed_at，**绝不含 name 字段或
中文名串**（权威实体绑定护栏）。响应回执号 route_no / accepted_at 回填。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from ..config import Config
from ..errors import ErrorCode
from .ledger import idempotency_key

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@dataclass
class WritebackResult:
    ok: bool
    route_no: str = ""
    accepted_at: str = ""
    error_code: str = ""
    action: str = ""       # written_back / reused / pending_writeback / failed
    reused: bool = False


def build_route_body(assignment_start: dict, assignment_end: dict, order_no: str,
                     tree_version: str, confirmed_by: str, confirmed_at: str) -> dict:
    """构造写回 body（只含 *_code 与锚点，无 name）。"""
    start_span = assignment_start.get("quote_span") or {}
    end_span = assignment_end.get("quote_span") or {}
    return {
        "order_no": order_no,
        "start_code": assignment_start.get("code", ""),
        "end_code": assignment_end.get("code", ""),
        "start_quote_span": {"start": start_span.get("start", 0), "end": start_span.get("end", 0)},
        "end_quote_span": {"start": end_span.get("start", 0), "end": end_span.get("end", 0)},
        "tree_version": tree_version,
        "assign_state": assignment_start.get("state", "confirmed"),
        "confirmed_by": confirmed_by,
        "confirmed_at": confirmed_at,
    }


def assert_no_name(body: dict) -> None:
    """权威绑定护栏：body 不得含 name 字段，位置码不得是中文名串。

    confirmed_by 按院内约定写工号/工位标识；这里只守住「跨系统只认 code」这条
    核心不变量：任何 ``*_name`` 键、以及 start_code/end_code 里的中文字串一律拦截。
    """
    forbidden_keys = {"name", "start_name", "end_name", "location_name"}
    if forbidden_keys & set(body.keys()):
        raise AssertionError("写回 body 含 name 字段，违反权威实体绑定（只认 code）")
    for code_field in ("start_code", "end_code"):
        value = body.get(code_field, "")
        if isinstance(value, str) and _CJK_RE.search(value):
            raise AssertionError(
                f"写回 body 的 {code_field} 出现中文名串：{value!r}，只能写位置码"
            )


class RoutesClient:
    """写回客户端。``ledger`` 命中即复用回执、不发请求。"""

    def __init__(self, config: Config, ledger, client: httpx.Client | None = None):
        self.config = config
        self.ledger = ledger
        self._client = client
        self.request_count = 0

    def _base_url(self) -> str:
        return self.config.get("DELIVERY_BASE_URL", "").rstrip("/")

    def write(self, body: dict, key: str | None = None) -> WritebackResult:
        assert_no_name(body)
        order_no = body["order_no"]
        key = key or idempotency_key(order_no, body["start_code"], body["end_code"])
        existing = self.ledger.lookup(key)
        if existing:
            return WritebackResult(ok=True, route_no=existing, action="reused", reused=True)

        base = self._base_url()
        if not base:
            return WritebackResult(False, error_code="WB_CONFIG_MISSING", action="failed")
        token = self.config.get("DELIVERY_API_TOKEN", "")
        headers = {
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": key,
        }
        client = self._client or httpx.Client(timeout=10.0)
        self.request_count += 1
        try:
            resp = client.post(base + "/api/v1/routes", json=body, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError):
            return WritebackResult(False, error_code=ErrorCode.WB_RETRY_EXHAUSTED.value,
                                   action="pending_writeback")
        if resp.status_code == 409:
            # 幂等冲突：复用既有回执（从响应或台账）
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            route = data.get("route_no") or self.ledger.lookup(key) or f"CONFLICT-{key[:8]}"
            self.ledger.record(key, order_no, route, body.get("tree_version", ""))
            return WritebackResult(True, route_no=route, action="reused", reused=True,
                                   error_code=ErrorCode.WB_CONFLICT_409.value)
        if resp.status_code == 422:
            return WritebackResult(False, error_code=ErrorCode.WB_VERSION_422.value,
                                   action="pending_writeback")
        if resp.status_code >= 500:
            return WritebackResult(False, error_code=ErrorCode.WB_RETRY_EXHAUSTED.value,
                                   action="pending_writeback")
        if resp.status_code >= 400:
            return WritebackResult(False, error_code=f"WB_HTTP_{resp.status_code}", action="failed")
        data = resp.json()
        route = data.get("route_no", "")
        accepted = data.get("accepted_at", "")
        self.ledger.record(key, order_no, route, body.get("tree_version", ""), accepted)
        return WritebackResult(True, route_no=route, accepted_at=accepted, action="written_back")
