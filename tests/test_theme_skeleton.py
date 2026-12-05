"""视觉骨架快照测试：终端七态 + 导出表格样式 + 四个子命令版式。

本层断言的是**可核对的产物**，不是「看起来对」：

1. 终端七态各有可核对产物 —— 状态只加样式不改内容（去 ANSI 后与原文逐字相等），
   且七态的 ANSI 序列互不相同（真的能区分开，不是同一套皮）。
2. 四个子命令的进度行与运行摘要版式齐全，空态与错态各有文案。
3. 空态 / 错态 / 降级 / 拒答的文案与 ``docs/ui-stack.md`` 决策五**逐字一致**
   （直接拿规范原文比对，不靠人肉对照）。
4. 导出 xlsx 骨架的样式值全部来自令牌：表头填充、冻结首行、隔行底色、
   数值右对齐 + 等宽字体 + 定点格式、命中原话列固定宽度、状态文字色。
5. 骨架里不出现 emoji 图标，也不出现浏览器默认样式残留（本产品无 Web 面）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from openpyxl import load_workbook

from delivery_locate import console
from delivery_locate.export import messages, skeleton
from delivery_locate.export.theme import (
    AnsiStyle,
    PRODUCT_STATE_LABEL,
    STATE_SEMANTIC,
    TerminalTheme,
    TokenSet,
    build_xlsx_styles,
    display_width,
    load_tokens,
    strip_ansi,
)

PROJECT = Path(__file__).resolve().parents[1]
DESIGN_MD = PROJECT / "docs" / "DESIGN.md"
UI_STACK_MD = PROJECT / "docs" / "ui-stack.md"
SOURCE_FILES = [
    PROJECT / "src" / "delivery_locate" / "console.py",
    PROJECT / "src" / "delivery_locate" / "export" / "theme.py",
    PROJECT / "src" / "delivery_locate" / "export" / "messages.py",
    PROJECT / "src" / "delivery_locate" / "export" / "skeleton.py",
]

#: UI 七态 + 空/错两态，与 docs/DESIGN.md §1.3 的中文标签一一对应。
SEVEN_STATES = {
    "default": "默认",
    "hover": "悬停",
    "pressed": "按下",
    "focus": "焦点可见",
    "disabled": "禁用",
    "loading": "加载",
    "empty": "空",
    "error": "错",
}

EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF]"
)
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")
#: 浏览器默认样式残留（本产品没有 Web 面，出现即说明串味了）。
BROWSER_RE = re.compile(
    r"<\s*/?\s*(html|body|head|div|span|table|tr|td|th|p|a|ul|li)\b"
    r"|\bfont-family\s*:"
    r"|\bbackground-color\s*:"
    r"|\bborder-radius\s*:"
    r"|\bfont-size\s*:",
    re.I,
)


@pytest.fixture(scope="module")
def theme() -> TerminalTheme:
    return TerminalTheme()


@pytest.fixture(scope="module")
def tokens() -> TokenSet:
    return load_tokens()


def _rgb(value) -> str:
    """openpyxl 的颜色是 8 位 ARGB，取后 6 位与令牌比对。"""
    return str(value)[-6:].upper()


def _token_rgb(value: str) -> str:
    """令牌里的 ``#RRGGBB`` 去掉井号，与 openpyxl 的 ARGB 后 6 位对齐。"""
    return str(value).lstrip("#").upper()[-6:]


# --------------------------------------------------------------------------
# 1. 终端七态
# --------------------------------------------------------------------------


def test_seven_states_covered_by_theme():
    assert set(STATE_SEMANTIC) == set(SEVEN_STATES), "终端主题的状态集合与设计文档不一致"
    design = DESIGN_MD.read_text(encoding="utf-8")
    for state, label in SEVEN_STATES.items():
        assert label in design, f"docs/DESIGN.md 里找不到「{label}」态（{state}）"


def test_each_state_renders_content_unchanged(theme: TerminalTheme):
    """状态只加样式，不改内容 —— 去 ANSI 后与原文逐字相等。"""
    for state in SEVEN_STATES:
        rendered = theme.render(state, "已指派 ROOM-SURG-2-312")
        assert strip_ansi(rendered) == "已指派 ROOM-SURG-2-312", f"{state} 态改动了正文"
        assert rendered.startswith("\x1b["), f"{state} 态没有 ANSI 序列"


def test_each_state_has_distinct_ansi(theme: TerminalTheme):
    """七态互不相同，否则等于没做状态区分。"""
    codes = {state: theme.style(state).sgr() for state in SEVEN_STATES}
    assert len(set(codes.values())) == len(SEVEN_STATES), f"状态样式有重复：{codes}"


def test_focus_state_not_color_only(theme: TerminalTheme):
    """焦点态不能只靠颜色：必须同时有下划线（docs/DESIGN.md §1.3）。"""
    sgr = theme.style("focus").sgr()
    assert "4" in sgr.split(";"), f"焦点态缺下划线：{sgr}"


def test_state_labels_carry_text_and_color(theme: TerminalTheme):
    """产品状态标签：文字 + 颜色双重承载（WCAG 1.4.1）。"""
    for state, (label_text, _semantic) in PRODUCT_STATE_LABEL.items():
        rendered = theme.render_state_label(state)
        assert strip_ansi(rendered) == label_text
        assert rendered.startswith("\x1b[")


def test_ansi_style_roundtrip():
    style = AnsiStyle(fg=("1", "94"), bg=("100",))
    assert style.sgr() == "1;94;100"
    assert style.wrap("x") == "\x1b[1;94;100mx\x1b[0m"
    assert strip_ansi(style.wrap("x")) == "x"


def test_display_width_counts_cjk_as_two_columns():
    assert display_width("已指派") == 6
    assert display_width("abc") == 3
    assert display_width("　") == 2


# --------------------------------------------------------------------------
# 2. 四个子命令的版式
# --------------------------------------------------------------------------


def test_progress_line_format():
    assert console.progress_line(12, 60) == "已处理 12/60"


def test_four_commands_have_summary_layout():
    for name, builder in (
        ("batch", console.batch_skeleton),
        ("commit", console.commit_skeleton),
        ("report", console.report_skeleton),
        ("eval", console.eval_skeleton),
    ):
        lines = builder()
        assert lines, f"{name} 子命令没有摘要输出"
        plain = [strip_ansi(line) for line in lines]
        assert any("批次" in line or "提交" in line or "评测" in line for line in plain), (
            f"{name} 子命令的摘要没有标题行"
        )


def test_batch_summary_contains_state_counts():
    plain = "\n".join(strip_ansi(line) for line in console.batch_skeleton())
    assert "已指派 104" in plain
    assert "歧义待确认 10" in plain
    assert "未处理 6" in plain
    assert "已处理" not in plain  # 进度行不进摘要


def test_summary_block_background_runs_through_the_whole_line():
    """摘要块底色要贯穿整行。

    每个彩色片段自带结尾的 ``\\x1b[0m`` 会把底色一起清掉，片段之间必须补回底色，
    否则摘要块会在第一段之后失去底色（肉眼可见的「样式只生效半行」）。
    """
    for line in console.batch_skeleton():
        parts = line.split("\x1b[0m")
        for part in parts[:-1]:
            assert part.startswith("\x1b[100m"), "摘要块底色在片段之间断了"


def test_summary_label_and_value_are_separated():
    plain = "\n".join(strip_ansi(line) for line in console.batch_skeleton())
    assert "读取配送单  60 单" in plain
    assert "端点判定    120 个：" in plain


def test_order_line_layout_carries_quote_and_state():
    line = console.order_line(
        order_no="YC-20261119-0137",
        start_name="营养科",
        start_code="DEPT-NUTR",
        end_name="312房",
        end_code="ROOM-SURG-2-312",
        quote="312 房",
        state="assigned",
    )
    plain = strip_ansi(line)
    assert "YC-20261119-0137" in plain
    assert "起 营养科(DEPT-NUTR)" in plain
    assert "止 312房(ROOM-SURG-2-312)" in plain
    assert "命中「312 房」" in plain
    assert "已指派" in plain


def test_empty_and_error_states_have_next_action():
    empty = "\n".join(strip_ansi(x) for x in console.empty_state())
    assert "inbox" in empty
    assert "下一步" in empty

    error = "\n".join(strip_ansi(x) for x in console.error_state("取数失败", "SPACE_FETCH_INCOMPLETE"))
    assert "SPACE_FETCH_INCOMPLETE" in error
    assert "下一步" in error


def test_degraded_banner_mentions_reason_and_scope():
    banner = strip_ansi(console.degraded_banner())
    assert "模型不可达" in banner
    assert "禁止提交" in banner


# --------------------------------------------------------------------------
# 3. 文案与规范逐字一致
# --------------------------------------------------------------------------


def test_messages_match_ui_stack_spec():
    spec = UI_STACK_MD.read_text(encoding="utf-8")
    assert messages.EMPTY_INBOX in spec, "空态文案与 docs/ui-stack.md 决策五不一致"
    assert messages.all_matched(60) in spec, "全命中文案与 docs/ui-stack.md 决策五不一致"
    assert messages.fetch_incomplete() in spec, "错态文案与 docs/ui-stack.md 决策五不一致"
    assert messages.DEGRADED in spec, "降级态文案与 docs/ui-stack.md 决策五不一致"
    assert messages.ambiguous(2) in spec, "拒答态文案与 docs/ui-stack.md 决策五不一致"


# --------------------------------------------------------------------------
# 4. 导出 xlsx 骨架样式
# --------------------------------------------------------------------------


def test_workbook_skeleton_styles_come_from_tokens(tmp_path: Path, tokens: TokenSet):
    styles = build_xlsx_styles(tokens)
    path = skeleton.render_skeleton_workbook(tmp_path / "skeleton.xlsx")
    assert path.exists()

    workbook = load_workbook(path)
    worksheet = workbook["站点指派表"]

    # 14 列
    assert [c.value for c in worksheet[1]] == skeleton.SKELETON_COLUMNS
    assert len(skeleton.SKELETON_COLUMNS) == 14

    # 表头：填充 / 字号 / 加粗取自令牌
    head = worksheet.cell(row=1, column=1)
    assert _rgb(head.fill.fgColor.rgb) == _token_rgb(tokens.require("xlsx.headerFill"))
    assert head.font.size == float(tokens.require("xlsx.headerFontSizePt"))
    assert head.font.bold is True
    assert worksheet.row_dimensions[1].height == float(tokens.require("xlsx.headerHeightPt"))

    # 粘性表头：冻结首行
    assert worksheet.freeze_panes == "A2"

    # 隔行底色（xlsx 没有「行悬停」，用隔行底色承担扫行定位）
    zebra = worksheet.cell(row=2, column=1)
    base = worksheet.cell(row=3, column=1)
    assert _rgb(zebra.fill.fgColor.rgb) == _token_rgb(tokens.require("color.surface.sunken"))
    assert _rgb(base.fill.fgColor.rgb) == _token_rgb(tokens.require("color.surface.base"))

    # 数值列右对齐 + 等宽字体 + 定点格式（tabular-nums 的等效实现）
    confidence_column = skeleton.SKELETON_COLUMNS.index("置信") + 1
    confidence = worksheet.cell(row=2, column=confidence_column)
    assert confidence.alignment.horizontal == tokens.require("xlsx.numericAlign")
    assert confidence.font.name == tokens.require("xlsx.monoFontName")
    assert confidence.number_format == tokens.require("xlsx.confidenceFormat")

    # 命中原话列固定宽度、不自动收缩（证据是立身之本）
    quote_column = skeleton.SKELETON_COLUMNS.index("命中原话") + 1
    letter = worksheet.cell(row=1, column=quote_column).column_letter
    assert worksheet.column_dimensions[letter].width == float(
        tokens.require("xlsx.quoteColumnWidth")
    )

    # 状态：文字 + 颜色双重承载
    status_column = skeleton.SKELETON_COLUMNS.index("状态") + 1
    assert worksheet.cell(row=2, column=status_column).value == "已指派"
    assert _rgb(worksheet.cell(row=2, column=status_column).font.color.rgb) == _token_rgb(tokens.require("color.success.ink"))
    assert _rgb(worksheet.cell(row=3, column=status_column).font.color.rgb) == _token_rgb(tokens.require("color.warning.ink"))


def test_workbook_empty_state(tmp_path: Path):
    path = skeleton.render_empty_workbook(tmp_path / "empty.xlsx")
    worksheet = load_workbook(path)["站点指派表"]
    assert worksheet.cell(row=1, column=1).value == messages.EMPTY_INBOX
    assert "下一步" in str(worksheet.cell(row=2, column=1).value)


def test_workbook_error_state(tmp_path: Path):
    path = skeleton.render_error_workbook(tmp_path / "error.xlsx")
    worksheet = load_workbook(path)["站点指派表"]
    assert worksheet.cell(row=1, column=1).value == messages.fetch_incomplete()
    assert "SPACE_FETCH_INCOMPLETE" in str(worksheet.cell(row=2, column=1).value)
    assert "下一步" in str(worksheet.cell(row=3, column=1).value)


# --------------------------------------------------------------------------
# 5. 无 emoji、无浏览器默认样式残留、无裸色值
# --------------------------------------------------------------------------


def test_no_emoji_in_skeleton_sources():
    for path in SOURCE_FILES:
        text = path.read_text(encoding="utf-8")
        assert not EMOJI_RE.search(text), f"{path.name} 里有 emoji 图标"


def test_no_browser_default_style_residue():
    for path in SOURCE_FILES:
        text = path.read_text(encoding="utf-8")
        assert not BROWSER_RE.search(text), f"{path.name} 里有浏览器默认样式残留"


def test_no_bare_hex_colors_in_skeleton_sources(tokens: TokenSet):
    """代码里除令牌外不写裸色值 —— 统一改色靠的就是这条。"""
    for path in SOURCE_FILES:
        hits = HEX_RE.findall(path.read_text(encoding="utf-8"))
        assert not hits, f"{path.name} 里有裸色值 {hits}"


def test_theme_only_references_existing_tokens(tokens: TokenSet):
    """主题引用的每个令牌名都必须真实存在于真源里（防拼错静默回落）。"""
    from delivery_locate.export.theme import _ANSI_BG_BY_TOKEN, _ANSI_FG_BY_TOKEN

    for name in list(_ANSI_FG_BY_TOKEN) + list(_ANSI_BG_BY_TOKEN):
        assert name in tokens, f"主题引用了不存在的令牌 {name}"
