"""T12 csv(GB18030 生僻字) reader + 正式接口两路逐字段相等。"""

from __future__ import annotations

import csv
from pathlib import Path

import httpx
import pytest

from delivery_locate.config import load_config
from delivery_locate.ingest.orders_api import OrdersApiAdapter
from delivery_locate.ingest.orders_file import read_orders_csv

CSV = Path(__file__).parent / "samples" / "配送单导出表_早班.csv"


def test_生僻字往返一致():
    result = read_orders_csv(CSV)
    assert result.encoding == "gb18030"
    assert any("䶮" in o.remark for o in result.orders)


def test_gbk解不开但gb18030可():
    with pytest.raises(UnicodeDecodeError):
        CSV.read_bytes().decode("gbk")


def test_csv路与接口路逐字段相等():
    csv_orders = read_orders_csv(CSV).orders
    payload = [{
        "order_no": o.order_no, "start_text": o.start_text, "end_text": o.end_text,
        "meal_shift": o.meal_shift, "dept": o.dept, "deadline": o.deadline, "remark": o.remark,
    } for o in csv_orders]
    def handler(req):
        return httpx.Response(200, json={"orders": payload, "failed_order_nos": []})
    cfg = load_config(env={"DELIVERY_BASE_URL": "http://delivery", "DELIVERY_API_TOKEN": "t"})
    api_orders = OrdersApiAdapter(cfg, client=httpx.Client(transport=httpx.MockTransport(handler))).fetch()
    assert len(api_orders) == len(csv_orders)
    for a, b in zip(api_orders, csv_orders):
        for f in ("order_no", "start_text", "end_text", "meal_shift", "dept", "deadline", "remark"):
            assert getattr(a, f) == getattr(b, f), f
