"""T12 配送单接口失败路径：超时 / 错误码 / 部分成功。"""

from __future__ import annotations

import httpx
import pytest

from delivery_locate.config import load_config
from delivery_locate.ingest.orders_api import OrdersApiAdapter, PartialOrderFailure
from delivery_locate.ingest.orders_file import OrderReadError

GOOD = {"order_no": "O-1", "start_text": "外科楼", "end_text": "营养科"}


def _adapter(handler):
    cfg = load_config(env={"DELIVERY_BASE_URL": "http://delivery", "DELIVERY_API_TOKEN": "t"})
    return OrdersApiAdapter(cfg, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_超时():
    def handler(req):
        raise httpx.TimeoutException("timeout")
    with pytest.raises(OrderReadError):
        _adapter(handler).fetch()


def test_错误码():
    def handler(req):
        return httpx.Response(500, json={})
    with pytest.raises(OrderReadError):
        _adapter(handler).fetch()


def test_部分成功明确指出缺哪几单():
    def handler(req):
        return httpx.Response(200, json={"orders": [GOOD], "failed_order_nos": ["O-9", "O-10"]})
    with pytest.raises(PartialOrderFailure) as exc:
        _adapter(handler).fetch()
    assert "O-9" in str(exc.value) and "O-10" in str(exc.value)


def test_空批次当作错误():
    def handler(req):
        return httpx.Response(200, json={"orders": []})
    with pytest.raises(OrderReadError):
        _adapter(handler).fetch()
