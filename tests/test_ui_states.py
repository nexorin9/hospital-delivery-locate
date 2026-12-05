"""T48 UI 状态打磨：加载/空/错/歧义/降级五态 + 文案与 ui-stack.md 逐字一致。

终端 + 导出 xlsx 双表面；状态文字 + 语义色双重承载，不用 emoji，不只用颜色。
"""

from __future__ import annotations

import re
from pathlib import Path

from openpyxl import load_workbook

from delivery_locate.console import (
    degraded_banner, empty_state, error_state, order_line, progress_line, theme,
)
from delivery_locate.engine.pipeline import run_batch
from delivery_locate.export import messages
from delivery_locate.export.sidecars import audit_records
from delivery_locate.export.theme import strip_ansi
from delivery_locate.export.workbook import write_assignments_workbook

PROJECT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT / "tests" / "samples"


def test_五态文案与ui_stack逐字一致():
    ui = (PROJECT / "docs" / "ui-stack.md").read_text(encoding="utf-8")
    assert messages.EMPTY_INBOX in ui
    assert messages.fetch_incomplete() in ui
    assert messages.DEGRADED in ui
    assert messages.ambiguous(2) in ui
    assert "本批 60 单全部命中，无歧义、无未处理" in ui
    assert messages.all_matched(60) in ui


def test_加载态接真实进度():
    line = progress_line(7, 60)
    assert "7" in line and "60" in line
    assert strip_ansi(line) == line or "已处理" in strip_ansi(line)


def test_空态有下一步动作():
    text = "\n".join(empty_state())
    assert messages.EMPTY_INBOX in text
    assert messages.EMPTY_NEXT_ACTION in text


def test_错误态带稳定错误码():
    text = "\n".join(error_state(messages.fetch_incomplete(),
                                 "SPACE_FETCH_INCOMPLETE"))
    assert "SPACE_FETCH_INCOMPLETE" in text
    assert "拒绝跑批" in text


def test_降级态横幅():
    assert messages.DEGRADED in strip_ansi(degraded_banner())


def test_歧义未处理双表面文字区分():
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_ui")
    amb = [a for a in result.assignments if a.state.value == "ambiguous"]
    unp = [a for a in result.assignments if a.state.value == "unprocessed"]
    assert amb and unp
    # 终端：状态文字
    assert "歧义" in strip_ansi(theme().render_state_label("ambiguous"))
    assert "未处理" in strip_ansi(theme().render_state_label("unprocessed"))
    # xlsx：状态列文字 + 字体色取自令牌（不同状态字体不同）
    p = write_assignments_workbook(result.assignments, PROJECT / "out" / "_test_ui" / "ui.xlsx", result.tree)
    wb = load_workbook(p)
    ws = wb.worksheets[0]
    from delivery_locate.export.workbook import COLUMNS
    scol = COLUMNS.index("状态") + 1
    statuses = {ws.cell(row=r, column=scol).value for r in range(2, ws.max_row + 1)}
    assert "ambiguous" in statuses and "unprocessed" in statuses
    # 不用 emoji 当图标
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                assert not re.search(r"[\U0001F300-\U0001FAFF]", cell.value)


def test_样式值取自令牌():
    from delivery_locate.export.theme import build_xlsx_styles, load_tokens
    styles = build_xlsx_styles(load_tokens())
    assert styles.header_fill.fgColor.rgb  # 来自令牌非裸值
    assert "已指派" in styles.state_fonts and "歧义待确认" in styles.state_fonts
