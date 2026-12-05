"""导出 xlsx 骨架：表头 / 粘性表头 / 隔行 / 数值右对齐 / 空态与错态。

**只渲染假数据，不接业务**：本任务先把「调度员每天要看的表面」的版式与样式
定死 —— 14 列的站点指派表、冻结首行、隔行底色、数值列右对齐 + 等宽字体、
空态与错态文案。后续任务（正式站点指派表、歧义清单、未处理清单、审计 json）
在这一套样式上加内容，**不另起一套样式**。

样式参数全部取自 ``design-system/tokens.json``（见 ``docs/DESIGN.md`` 第二节），
代码里不写裸色值与裸字号。

两点术语对齐：

* **「行悬停」在 xlsx 里没有对应控件** —— 静态表格用**隔行底色**
  （``color.surface.sunken``）承担同样的「扫行定位」作用；
* **xlsx 没有 ``tabular-nums``** —— 用**等宽字体 + 右对齐 + 定点数字格式**
  等效实现（``docs/DESIGN.md`` §2.4）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from . import messages
from .theme import (
    XLSX_MONO_COLUMNS,
    XLSX_NUMERIC_COLUMNS,
    XlsxStyles,
    apply_column_widths,
    build_xlsx_styles,
    load_tokens,
)

#: 站点指派表的 14 列（列序与 docs/ui-stack.md 决策五一致）。
SKELETON_COLUMNS: list[str] = [
    "订单号",
    "起点描述",
    "起点位置码",
    "终点描述",
    "终点位置码",
    "命中原话",
    "候选集版本",
    "状态",
    "置信",
    "被排除兄弟节点",
    "排除理由",
    "人工确认",
    "确认人",
    "确认时间",
]

#: 骨架用的假数据（**不是**业务数据，只为把版式渲染出来看效果）。
FAKE_ROWS: list[dict[str, Any]] = [
    {
        "订单号": "YC-20261119-0137",
        "起点描述": "营养科配餐间",
        "起点位置码": "DEPT-NUTR",
        "终点描述": "住院部 3 楼 312 房",
        "终点位置码": "ROOM-SURG-2-312",
        "命中原话": "312 房",
        "候选集版本": "SP-2026-11-19",
        "状态": "已指派",
        "置信": 0.97,
        "被排除兄弟节点": "",
        "排除理由": "",
        "人工确认": "",
        "确认人": "",
        "确认时间": "",
    },
    {
        "订单号": "YC-20261119-0138",
        "起点描述": "住院部 2 楼 儿科",
        "起点位置码": "",
        "终点描述": "门诊楼 2 楼 儿科",
        "终点位置码": "",
        "命中原话": "",
        "候选集版本": "SP-2026-11-19",
        "状态": "歧义待确认",
        "置信": 0.41,
        "被排除兄弟节点": "DEPT-PED-WARD（住院楼/2F/儿科）",
        "排除理由": "同层命中 2 个在册位置，无法判定唯一去向",
        "人工确认": "",
        "确认人": "",
        "确认时间": "",
    },
    {
        "订单号": "YC-20261119-0139",
        "起点描述": "急诊科",
        "起点位置码": "DEPT-ER",
        "终点描述": "",
        "终点位置码": "",
        "命中原话": "",
        "候选集版本": "SP-2026-11-19",
        "状态": "未处理",
        "置信": 0.0,
        "被排除兄弟节点": "",
        "排除理由": "终点描述为空，无法定位位置",
        "人工确认": "",
        "确认人": "",
        "确认时间": "",
    },
]


def _styles() -> XlsxStyles:
    """按令牌装配样式包（每次调用都从真源读，不缓存，避免改了令牌不生效）。"""
    return build_xlsx_styles(load_tokens())


def _write_header(worksheet: Worksheet, columns: Sequence[str], styles: XlsxStyles) -> None:
    """写表头：填充 / 字体 / 边框 / 换行全部取自令牌。"""
    for index, column in enumerate(columns, start=1):
        cell = worksheet.cell(row=1, column=index, value=column)
        cell.font = styles.header_font
        cell.fill = styles.header_fill
        cell.alignment = styles.header_alignment
        cell.border = styles.border
    worksheet.row_dimensions[1].height = styles.header_height


def _write_body_row(
    worksheet: Worksheet,
    row_index: int,
    columns: Sequence[str],
    row: dict[str, Any],
    styles: XlsxStyles,
) -> None:
    """写一行数据：隔行底色 + 数值右对齐等宽 + 状态文字色双重承载。"""
    for index, column in enumerate(columns, start=1):
        value = row.get(column, "")
        cell = worksheet.cell(row=row_index, column=index, value=value)
        cell.border = styles.border
        cell.fill = styles.zebra_fill if row_index % 2 == 0 else styles.body_fill
        if column in XLSX_NUMERIC_COLUMNS:
            cell.alignment = styles.numeric_alignment
            cell.font = styles.mono_font
            cell.number_format = styles.confidence_format
        else:
            cell.alignment = styles.text_alignment
            cell.font = styles.mono_font if column in XLSX_MONO_COLUMNS else styles.body_font
        if column == "状态":
            state_font = styles.state_fonts.get(str(value))
            if state_font is not None:
                cell.font = state_font
    worksheet.row_dimensions[row_index].height = styles.row_height


def render_skeleton_workbook(path: str | Path, rows: Sequence[dict[str, Any]] | None = None) -> Path:
    """渲染站点指派表骨架（假数据），返回落盘路径。"""
    styles = _styles()
    data = list(rows) if rows is not None else list(FAKE_ROWS)

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "站点指派表"
    _write_header(worksheet, SKELETON_COLUMNS, styles)
    for offset, row in enumerate(data):
        _write_body_row(worksheet, offset + 2, SKELETON_COLUMNS, row, styles)

    # 粘性表头：冻结首行。
    worksheet.freeze_panes = "A2"
    apply_column_widths(worksheet, styles, SKELETON_COLUMNS)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def render_empty_workbook(path: str | Path, message: str = messages.EMPTY_INBOX) -> Path:
    """渲染空态工作簿：首行给文案 + 下一步动作，不用空白页。"""
    styles = _styles()
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "站点指派表"

    head = worksheet.cell(row=1, column=1, value=message)
    head.font = styles.secondary_font
    head.alignment = styles.text_alignment
    action = worksheet.cell(row=2, column=1, value=f"下一步：{messages.EMPTY_NEXT_ACTION}")
    action.font = styles.secondary_font
    action.alignment = styles.text_alignment

    # 消息列沿用「命中原话」列宽（证据列最宽，消息不折行）。
    worksheet.column_dimensions["A"].width = styles.widths["命中原话"]
    worksheet.row_dimensions[1].height = styles.row_height
    worksheet.row_dimensions[2].height = styles.row_height

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def render_error_workbook(
    path: str | Path,
    message: str | None = None,
    error_code: str = "SPACE_FETCH_INCOMPLETE",
) -> Path:
    """渲染错态工作簿：首行给文案 + 稳定错误码 + 处置动作。"""
    styles = _styles()
    text = message if message is not None else messages.fetch_incomplete()
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "站点指派表"

    head = worksheet.cell(row=1, column=1, value=text)
    head.font = styles.error_font
    head.alignment = styles.text_alignment
    code = worksheet.cell(row=2, column=1, value=f"错误码：{error_code}")
    code.font = styles.error_font
    code.alignment = styles.text_alignment
    action = worksheet.cell(row=3, column=1, value=f"下一步：{messages.ERROR_NEXT_ACTION}")
    action.font = styles.secondary_font
    action.alignment = styles.text_alignment

    worksheet.column_dimensions["A"].width = styles.widths["命中原话"]
    for index in (1, 2, 3):
        worksheet.row_dimensions[index].height = styles.row_height

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path
