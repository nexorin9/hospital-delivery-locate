"""T11 xlsx reader：合并单元格全行号 / 多表头 / 脏行 / 空值 / 超长字段。"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from delivery_locate.ingest.orders_file import OrderReadError, read_orders_xlsx

SAMPLE = Path(__file__).parent / "samples" / "配送单导出表_早班.xlsx"


def _make_xlsx(path, rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    wb.save(path)


def test_合并单元格保留全部物理行号():
    result = read_orders_xlsx(SAMPLE)
    merged = [o for o in result.orders if o.order_no == "YC-20261119-0008"]
    assert len(merged) == 1
    assert merged[0].raw_row_nos == [9, 10]


def test_多表头识别():
    wb = Workbook()
    ws = wb.active
    ws.append(["随机标题行", "", ""])
    ws.append(["订单号", "起点描述", "终点描述", "餐次", "订餐科室", "送达时限", "备注"])
    ws.append(["O-1", "外科楼", "营养科", "早餐", "营养科", "11:30", ""])
    p = Path("/tmp/multi_header.xlsx")
    wb.save(p)
    result = read_orders_xlsx(p)
    assert len(result.orders) == 1
    assert result.orders[0].order_no == "O-1"


def test_脏行空终点进未处理():
    wb = Workbook()
    ws = wb.active
    ws.append(["订单号", "起点描述", "终点描述", "餐次", "订餐科室", "送达时限", "备注"])
    ws.append(["", "外科楼", "营养科", "", "", "", ""])
    ws.append(["O-2", "外科楼", "", "", "", "", ""])
    p = Path("/tmp/dirty.xlsx")
    wb.save(p)
    result = read_orders_xlsx(p)
    assert len(result.dirty_rows) == 1
    assert result.dirty_rows[0].reason == "订单号为空"
    assert any(o.order_no == "O-2" and not o.end_text for o in result.orders)


def test_认不出表头报错():
    wb = Workbook()
    ws = wb.active
    ws.append(["甲", "乙", "丙"])
    ws.append(["1", "2", "3"])
    p = Path("/tmp/no_header.xlsx")
    wb.save(p)
    with pytest.raises(OrderReadError):
        read_orders_xlsx(p)


def test_超长字段不截断():
    long_text = "外科楼" * 200
    wb = Workbook()
    ws = wb.active
    ws.append(["订单号", "起点描述", "终点描述"])
    ws.append(["O-LONG", long_text, "营养科"])
    p = Path("/tmp/long.xlsx")
    wb.save(p)
    result = read_orders_xlsx(p)
    assert result.orders[0].start_text == long_text
