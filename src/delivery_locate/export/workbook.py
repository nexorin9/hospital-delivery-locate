"""站点指派表 xlsx（T38）：14 列、粘性表头、命中原话列不收缩、超 200 行分页签。

样式全部取自 design-system 令牌（复用 T3 的 build_xlsx_styles），代码里不写裸
色值与裸字号。数值列右对齐 + 等宽 + 定点格式（tabular-nums 的 xlsx 等价）。
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from ..models import Assignment, AssignState, SpaceTree
from .theme import TokenSet, build_xlsx_styles, load_tokens

# 14 列（spec 决策五 / T38）
COLUMNS = [
    "订单号", "起点描述", "起点位置码", "终点描述", "终点位置码",
    "命中原话", "候选集版本", "状态", "置信", "被排除兄弟节点",
    "排除理由", "人工确认", "确认人", "确认时间",
]
PAGE_SIZE = 200
QUOTE_COLUMN = "命中原话"


def _as_bool(value) -> str:
    return "是" if value else "否"


def assignment_rows(
    assignments: list[Assignment], tree: SpaceTree | None = None
) -> list[dict]:
    """把端点级 Assignment 合并成订单级行（起点+终点各占对应列）。"""
    by_order: dict[str, dict] = {}
    for a in assignments:
        row = by_order.setdefault(a.order_no, {
            "订单号": a.order_no, "起点描述": "", "起点位置码": "", "终点描述": "",
            "终点位置码": "", "命中原话": "", "候选集版本": a.tree_version, "状态": "",
            "置信": 0.0, "被排除兄弟节点": "", "排除理由": "", "人工确认": "否",
            "确认人": "", "确认时间": "",
        })
        prefix = "起点" if a.endpoint == "start" else "终点"
        row[f"{prefix}描述"] = a.source_text
        row[f"{prefix}位置码"] = a.code
        if a.quote_span:
            row["命中原话"] = (row["命中原话"] + "；" if row["命中原话"] else "") + a.quote_span.text
        if a.suspect or a.state == AssignState.AMBIGUOUS:
            row["状态"] = "ambiguous"
        elif a.state == AssignState.UNPROCESSED:
            row["状态"] = "unprocessed"
        elif not row["状态"] or row["状态"] == "unprocessed":
            row["状态"] = a.state.value
        row["置信"] = max(row["置信"], a.confidence)
        if a.excluded_siblings:
            row["被排除兄弟节点"] = "、".join(a.excluded_siblings)
        if a.reason:
            row["排除理由"] = (row["排除理由"] + "；" if row["排除理由"] else "") + a.reason
        if a.confirmed:
            row["人工确认"] = "是"
            row["确认人"] = a.confirmed_by
            row["确认时间"] = a.confirmed_at
    return list(by_order.values())


def _write_sheet(ws, rows: list[dict], styles, page_no: int = 0) -> None:
    ws.append(COLUMNS)
    for col in range(1, len(COLUMNS) + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = styles.header_font
        cell.fill = styles.header_fill
        cell.border = styles.border
        cell.alignment = styles.header_alignment
    ws.row_dimensions[1].height = styles.header_height
    ws.freeze_panes = "A2"

    numeric_cols = {"置信"}
    mono_cols = {"订单号", "起点位置码", "终点位置码", "命中原话", "候选集版本", "被排除兄弟节点"}
    for r_idx, row in enumerate(rows, start=2):
        for c_idx, name in enumerate(COLUMNS, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=row.get(name, ""))
            cell.border = styles.border
            if name in numeric_cols:
                cell.font = styles.mono_font
                cell.alignment = styles.numeric_alignment
                cell.number_format = styles.confidence_format
            elif name in mono_cols:
                cell.font = styles.mono_font
                cell.alignment = styles.text_alignment
            else:
                cell.font = styles.body_font
                cell.alignment = styles.text_alignment
            if r_idx % 2 == 0:
                cell.fill = styles.zebra_fill
            if name == "状态":
                state_label = str(row.get(name, ""))
                font = styles.state_fonts.get(
                    {"ambiguous": "歧义待确认", "unprocessed": "未处理",
                     "assigned": "已指派"}.get(state_label, state_label),
                    styles.body_font,
                )
                cell.font = font
        ws.row_dimensions[r_idx].height = styles.row_height

    # 列宽全部来自令牌；命中原话列固定宽度不自动收缩（evidence 是立身之本）。
    for col_name in ("订单号", "起点位置码", "终点位置码", "命中原话", "状态", "置信"):
        width = styles.widths.get(col_name)
        if width is not None:
            letter = ws.cell(row=1, column=COLUMNS.index(col_name) + 1).column_letter
            ws.column_dimensions[letter].width = width


def write_workbook(
    rows: list[dict], path: str | Path, tokens: TokenSet | None = None,
    degraded_banner: str = "",
) -> Path:
    """写站点指派表；超过 PAGE_SIZE 自动分页签，分页后每页同样有表头与冻结。"""
    tokens = tokens or load_tokens()
    styles = build_xlsx_styles(tokens)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.worksheets[0])
    chunks = [rows[i:i + PAGE_SIZE] for i in range(0, len(rows), PAGE_SIZE)] or [[]]
    for page_no, chunk in enumerate(chunks, start=1):
        ws = wb.create_sheet(f"页{page_no}")
        _write_sheet(ws, chunk, styles, page_no)
        if degraded_banner:
            ws.insert_rows(1)
            cell = ws.cell(row=1, column=1, value=f"降级提示：{degraded_banner}")
            cell.font = styles.error_font
            ws.freeze_panes = "A3"
    wb.save(path)
    return path


def write_assignments_workbook(
    assignments: list[Assignment], path: str | Path, tree: SpaceTree | None = None,
    degraded_banner: str = "",
) -> Path:
    return write_workbook(assignment_rows(assignments, tree), path,
                          degraded_banner=degraded_banner)
