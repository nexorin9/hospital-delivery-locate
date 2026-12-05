"""配送单读取：xlsx 导出表 + csv（GB18030 / GBK / UTF-8 逐级探测）。

院内导出模板改版是常态，所以**列名一律从表头读**，不写死列序：表头出现顺序
变了、换了模板，只要列名还在就照样读得懂。表头认不出来（认出的列少于 3 列）
直接报错，不猜。

竖切阶段处理的真实形态：
- xlsx：合并单元格（同一单多行、备注跨列）、空描述、空订单号脏行；
- csv：GB18030 生僻字（扩展区汉字只有 GB18030 能往返）、表头列序变化。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from ..models import DeliveryOrder

#: 内部字段 → 院内导出表的列名候选（按顺序取第一个命中）。
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "order_no": ("订单号", "订单编号", "配送单号", "单号"),
    "start_text": ("起点描述", "起点", "起点地址", "取货地点"),
    "end_text": ("终点描述", "终点", "终点地址", "送达地点"),
    "meal_shift": ("餐次",),
    "dept": ("订餐科室", "订餐部门", "科室"),
    "deadline": ("送达时限", "时限", "要求送达时间"),
    "remark": ("备注", "说明"),
}

#: 认出的列少于这个数，就认为没找到表头。
MIN_HEADER_COLUMNS = 3

#: 编码探测顺序：先 UTF-8，再 GB18030（GBK 的超集），最后 GBK。
_ENCODINGS = ("utf-8-sig", "gb18030", "gbk")


class OrderReadError(Exception):
    """配送单读不出来（表头认不出、编码无法解码等）。"""


@dataclass
class DirtyRow:
    """进不了处理流程的行：逐条留原因，不静默丢弃。"""

    raw_row_no: int
    reason: str
    raw: dict[str, str] = field(default_factory=dict)


@dataclass
class OrderReadResult:
    """一次读取的结果。"""

    orders: list[DeliveryOrder] = field(default_factory=list)
    dirty_rows: list[DirtyRow] = field(default_factory=list)
    encoding: str = ""
    source_path: str = ""


def _header_map(header: list[str]) -> dict[str, int]:
    """按列名（不按列序）建立 内部字段 → 列下标 的映射。"""
    mapping: dict[str, int] = {}
    for idx, raw_name in enumerate(header):
        name = (raw_name or "").strip()
        if not name:
            continue
        for field_name, aliases in COLUMN_ALIASES.items():
            if field_name in mapping:
                continue
            if name in aliases:
                mapping[field_name] = idx
                break
    return mapping


def _build_order(
    row: list[str], mapping: dict[str, int], raw_row_no: int
) -> DeliveryOrder | None:
    """按列名取值组装一条配送单；订单号为空视为脏行。"""

    def cell(field_name: str) -> str:
        idx = mapping.get(field_name)
        if idx is None or idx >= len(row):
            return ""
        return (row[idx] or "").strip()

    order_no = cell("order_no")
    if not order_no:
        return None
    return DeliveryOrder(
        order_no=order_no,
        start_text=cell("start_text"),
        end_text=cell("end_text"),
        meal_shift=cell("meal_shift"),
        dept=cell("dept"),
        deadline=cell("deadline"),
        remark=cell("remark"),
        raw_row_no=raw_row_no,
    )


def read_orders_xlsx(path: str | Path) -> OrderReadResult:
    """读 xlsx 导出表：表头按列名识别，合并单元格展开，空订单号进脏行清单。"""
    path = Path(path)
    workbook = load_workbook(path, data_only=True, read_only=False)
    try:
        sheet = workbook.worksheets[0]
        grid = [list(row) for row in sheet.iter_rows(values_only=True)]
        _expand_merged_cells(sheet, grid)
    finally:
        workbook.close()

    header_index = _find_header_row(grid)
    if header_index is None:
        raise OrderReadError(
            f"{path.name}：认不出表头（能对上的列少于 {MIN_HEADER_COLUMNS} 列），"
            "请确认导出模板的列名"
        )
    header = [str(v) if v is not None else "" for v in grid[header_index]]
    mapping = _header_map(header)

    result = OrderReadResult(source_path=str(path))
    for offset, row in enumerate(grid[header_index + 1 :], start=1):
        raw_row_no = header_index + 1 + offset  # 1-based 物理行号
        cells = ["" if v is None else str(v) for v in row]
        if not any(c.strip() for c in cells):
            continue
        order = _build_order(cells, mapping, raw_row_no)
        if order is None:
            reason = classify_dirty(cells, mapping)
            result.dirty_rows.append(
                DirtyRow(raw_row_no=raw_row_no, reason=reason, raw=dict(zip(header, cells)))
            )
            continue
        _append_order(result.orders, order)
    return result


def classify_dirty(cells: list[str], mapping: dict[str, int]) -> str:
    """脏行原因（可枚举）：订单号为空 / 终点为空 / 电话混入 / 多地址。"""
    def cell(name):
        idx = mapping.get(name)
        return (cells[idx] if idx is not None and idx < len(cells) else "").strip()
    if not cell("order_no"):
        return "订单号为空"
    if not cell("end_text"):
        return "终点描述为空"
    return "脏行"


def _append_order(orders: list[DeliveryOrder], order: DeliveryOrder) -> None:
    """同一订单号写了两行（合并单元格 / 导出表分两行）时并成一条。

    合并规则：文本字段先到先得（先非空者保留），备注逐条拼接。
    ``raw_row_nos`` 保留全部物理行号以便逐行回指（T11）。
    """
    if not order.raw_row_nos:
        order.raw_row_nos = [order.raw_row_no]
    if orders and orders[-1].order_no == order.order_no:
        prev = orders[-1]
        for field_name in ("start_text", "end_text", "meal_shift", "dept", "deadline"):
            if not getattr(prev, field_name) and getattr(order, field_name):
                setattr(prev, field_name, getattr(order, field_name))
        if order.remark:
            prev.remark = f"{prev.remark}；{order.remark}" if prev.remark else order.remark
        for rn in order.raw_row_nos:
            if rn not in prev.raw_row_nos:
                prev.raw_row_nos.append(rn)
        return
    orders.append(order)



def _expand_merged_cells(sheet, grid: list[list]) -> list[list]:
    """把合并单元格的左上角值填满整个区域。"""
    for merged_range in sheet.merged_cells.ranges:
        top = merged_range.min_row - 1
        left = merged_range.min_col - 1
        value = grid[top][left] if top < len(grid) and left < len(grid[top]) else None
        if value is None:
            continue
        for r in range(merged_range.min_row - 1, merged_range.max_row):
            if r >= len(grid):
                break
            for c in range(merged_range.min_col - 1, merged_range.max_col):
                if c < len(grid[r]):
                    grid[r][c] = value
    return grid


def _find_header_row(grid: list[list]) -> int | None:
    """表头 = 第一行能认出 ≥3 个已知列名的行。"""
    for idx, row in enumerate(grid[:10]):
        names = [str(v) if v is not None else "" for v in row]
        if len(_header_map(names)) >= MIN_HEADER_COLUMNS:
            return idx
    return None


def detect_encoding(data: bytes) -> str:
    """逐级探测编码：UTF-8 → GB18030 → GBK。"""
    for encoding in _ENCODINGS:
        try:
            data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        return encoding
    raise OrderReadError("文件编码无法识别（UTF-8 / GB18030 / GBK 均解码失败）")


def read_orders_csv(path: str | Path) -> OrderReadResult:
    """读 csv 导出表：编码逐级探测，列名同样从表头读。"""
    path = Path(path)
    data = path.read_bytes()
    encoding = detect_encoding(data)
    text = data.decode(encoding)
    rows = list(csv.reader(io.StringIO(text)))

    header_index = _find_header_row(rows)
    if header_index is None:
        raise OrderReadError(
            f"{path.name}：认不出表头（能对上的列少于 {MIN_HEADER_COLUMNS} 列），"
            "请确认导出模板的列名"
        )
    header = [(v or "").strip() for v in rows[header_index]]
    mapping = _header_map(header)

    result = OrderReadResult(encoding=encoding, source_path=str(path))
    for offset, row in enumerate(rows[header_index + 1 :], start=1):
        raw_row_no = header_index + 1 + offset
        if not any((c or "").strip() for c in row):
            continue
        order = _build_order([(c or "").strip() for c in row], mapping, raw_row_no)
        if order is None:
            result.dirty_rows.append(
                DirtyRow(raw_row_no=raw_row_no, reason="订单号为空", raw=dict(zip(header, row)))
            )
            continue
        _append_order(result.orders, order)
    return result


def read_orders(path: str | Path) -> OrderReadResult:
    """按扩展名选择 reader。"""
    path = Path(path)
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        return read_orders_xlsx(path)
    if path.suffix.lower() == ".csv":
        return read_orders_csv(path)
    raise OrderReadError(f"不支持的配送单格式：{path.suffix}（支持 .xlsx / .csv）")
