"""T10 四路 adapter 共享统一 fetch() Protocol。"""

from __future__ import annotations

from delivery_locate.ingest.common import OrderAdapter, SpaceAdapter
from delivery_locate.ingest.orders_api import OrdersApiAdapter
from delivery_locate.ingest.space_api import ApiSpaceAdapter
from delivery_locate.ingest.space_file import FileSpaceAdapter
from delivery_locate.ingest.space_sql import SqlSpaceAdapter


def test_三路空间adapter符合协议():
    adapters = [
        FileSpaceAdapter("x.csv"),
        ApiSpaceAdapter(None),
        SqlSpaceAdapter(None),
    ]
    for a in adapters:
        assert isinstance(a, SpaceAdapter), type(a).__name__


def test_配送单接口adapter符合协议():
    assert isinstance(OrdersApiAdapter(None), OrderAdapter)


def test_协议要求fetch方法():
    assert hasattr(SpaceAdapter, "fetch")
    assert hasattr(OrderAdapter, "fetch")
