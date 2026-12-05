"""令牌落地层：``design-system/tokens.json`` → 终端 ANSI 主题 + 导出 xlsx 样式规格。

**真源唯一**（见 ``design-system/MASTER.md`` 第一节）：

* **终端侧**：终端只有 16 个 ANSI 色槽，hex 落不到屏幕上，所以按
  ``docs/DESIGN.md`` §1.2 的槽位表把令牌映射到 SGR 序号。**色值真源仍是
  tokens.json** —— 槽位表只决定「落到哪个色槽」，改 hex 不会让屏幕变色，
  这是终端的物理限制，不是令牌漂移。
* **xlsx 侧**：直接用 hex 真源，不做任何映射；列宽 / 行高 / 字号 / 数字格式
  同样取自 ``xlsx.*`` 段，代码里不写裸色值与裸字号。

加载失败一律显式报错（``ThemeError``），**不回落硬编码默认值**：静默回落会让
「统一改色」失效，而这正是令牌层要解决的问题。
"""

from __future__ import annotations

import json
import os
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

#: 令牌真源相对仓库根的位置。
TOKENS_RELATIVE_PATH = Path("design-system") / "tokens.json"

#: 覆盖令牌真源路径的环境变量（院内离线安装时由运维指向部署目录）。
TOKENS_ENV_VAR = "DELIVERY_TOKENS_PATH"


class ThemeError(RuntimeError):
    """令牌真源读不出来 / 结构不对 / 引用了不存在的令牌。"""


# --------------------------------------------------------------------------
# 令牌加载
# --------------------------------------------------------------------------


def _flatten(node: Any, prefix: str = "") -> dict[str, Any]:
    """把 DTCG 树折成 ``{点号路径: 叶子值}``（与 docs/DESIGN.md 第三节一致）。"""
    out: dict[str, Any] = {}
    if isinstance(node, dict) and "$value" in node:
        out[prefix] = node["$value"]
    elif isinstance(node, dict):
        for key, value in node.items():
            if key.startswith("$"):
                continue
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
    return out


def find_tokens_path(explicit: str | Path | None = None) -> Path:
    """定位令牌真源。

    查找顺序：显式路径 → 环境变量 ``DELIVERY_TOKENS_PATH`` → 从本文件向上找
    ``design-system/tokens.json``（仓库内运行命中）→ 从当前工作目录向上找。
    找不到就显式报错，**不回落任何默认值**。
    """
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_value = os.environ.get(TOKENS_ENV_VAR)
    if env_value:
        candidates.append(Path(env_value))
    for parent in Path(__file__).resolve().parents:
        candidates.append(parent / TOKENS_RELATIVE_PATH)
    cwd = Path.cwd().resolve()
    for parent in (cwd, *cwd.parents):
        candidates.append(parent / TOKENS_RELATIVE_PATH)

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ThemeError(
        "找不到设计令牌真源 design-system/tokens.json；"
        f"请在仓库内运行，或用环境变量 {TOKENS_ENV_VAR} 指向它"
    )


class TokenSet:
    """扁平令牌集：键为点号路径（``color.primary.base``）。"""

    def __init__(self, values: Mapping[str, Any], source: Path | None = None) -> None:
        self._values = dict(values)
        self.source = source

    def __contains__(self, name: object) -> bool:
        return name in self._values

    def __len__(self) -> int:
        return len(self._values)

    def names(self) -> list[str]:
        return sorted(self._values)

    def get(self, name: str, default: Any = None) -> Any:
        return self._values.get(name, default)

    def require(self, name: str) -> str:
        """取令牌；**缺令牌显式报错**，不返回默认值（静默默认值 = 令牌层失效）。"""
        if name not in self._values:
            where = self.source or "（未知来源）"
            raise ThemeError(f"令牌 {name} 不在真源 {where} 里")
        return str(self._values[name])

    def require_number(self, name: str) -> float:
        raw = self.require(name)
        try:
            return float(raw)
        except (TypeError, ValueError) as exc:
            raise ThemeError(f"令牌 {name} 的取值 {raw!r} 不是数字") from exc

    def require_bool(self, name: str) -> bool:
        raw = str(self.require(name)).strip().lower()
        if raw in {"true", "1", "yes"}:
            return True
        if raw in {"false", "0", "no"}:
            return False
        raise ThemeError(f"令牌 {name} 的取值 {raw!r} 不是布尔值")


def load_tokens(path: str | Path | None = None) -> TokenSet:
    """读令牌真源并折成扁平令牌集。"""
    tokens_path = find_tokens_path(path)
    try:
        raw = json.loads(tokens_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ThemeError(f"设计令牌真源读不出来：{tokens_path}（{exc}）") from exc
    values = _flatten(raw)
    if not values:
        raise ThemeError(f"设计令牌真源里一个叶子令牌都没有：{tokens_path}")
    return TokenSet(values, tokens_path)


# --------------------------------------------------------------------------
# 终端 ANSI 主题
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class AnsiStyle:
    """一段 ANSI 样式：前景参数 + 背景参数（SGR 序号）。"""

    fg: tuple[str, ...] = ()
    bg: tuple[str, ...] = ()

    def sgr(self) -> str:
        return ";".join((*self.fg, *self.bg))

    def wrap(self, text: str) -> str:
        if not self.sgr():
            return text
        return f"\x1b[{self.sgr()}m{text}\x1b[0m"


#: 令牌 → 终端前景 SGR 槽位（按 docs/DESIGN.md §1.2 的映射表）。
_ANSI_FG_BY_TOKEN: dict[str, tuple[str, ...]] = {
    "color.text.primary": ("39",),
    "color.text.secondary": ("90",),
    "color.text.placeholder": ("2", "90"),
    "color.text.disabled": ("2", "90"),
    "color.text.inverse": ("97",),
    "color.border.hairline": ("90",),
    "color.border.focus": ("1", "4", "94"),
    "color.primary.base": ("1", "94"),
    "color.primary.strong": ("34",),
    "color.success.base": ("32",),
    "color.warning.base": ("33",),
    "color.danger.base": ("31",),
    "color.info.base": ("36",),
    "color.model.base": ("35",),
}

#: 令牌 → 终端背景 SGR 槽位。
_ANSI_BG_BY_TOKEN: dict[str, tuple[str, ...]] = {
    "color.surface.subtle": ("100",),
    "color.surface.sunken": ("100",),
    "color.banner.degradedBg": ("43",),
}

#: 语义名 → 令牌。语义色是「颜色语义」，与「UI 七态」是两层，不要混用。
_SEMANTIC_TOKEN: dict[str, str] = {
    "text": "color.text.primary",
    "primary": "color.primary.base",
    "primary_strong": "color.primary.strong",
    "focus": "color.border.focus",
    "secondary": "color.text.secondary",
    "placeholder": "color.text.placeholder",
    "disabled": "color.text.disabled",
    "inverse": "color.text.inverse",
    "success": "color.success.base",
    "warning": "color.warning.base",
    "danger": "color.danger.base",
    "info": "color.info.base",
    "model": "color.model.base",
}

#: UI 七态 → 语义色。终端没有悬停/按下，七态翻译成行内可辨的呈现方式
#: （见 docs/DESIGN.md §1.3）。
STATE_SEMANTIC: dict[str, str] = {
    "default": "text",
    "hover": "primary",
    "pressed": "primary_strong",
    "focus": "focus",
    "disabled": "disabled",
    "loading": "info",
    "empty": "secondary",
    "error": "danger",
}

#: 产品状态 → （标签文字, 语义色）。状态**必须**文字 + 颜色双重承载
#: （WCAG 1.4.1：不得只用颜色区分状态）。
PRODUCT_STATE_LABEL: dict[str, tuple[str, str]] = {
    "assigned": ("已指派", "success"),
    "ambiguous": ("歧义待确认", "warning"),
    "unprocessed": ("未处理", "danger"),
    "degraded": ("降级", "inverse"),
}


class TerminalTheme:
    """终端 ANSI 主题：七态 + 语义色 + 产品状态标签。"""

    def __init__(self, tokens: TokenSet | None = None) -> None:
        self.tokens = tokens if tokens is not None else load_tokens()
        needed = set(_ANSI_FG_BY_TOKEN) | set(_ANSI_BG_BY_TOKEN)
        missing = sorted(name for name in needed if name not in self.tokens)
        if missing:
            raise ThemeError(f"令牌真源缺 {'、'.join(missing)}，终端主题无法建立")

    # -- 样式 ------------------------------------------------------------

    def style_for_semantic(self, semantic: str) -> AnsiStyle:
        if semantic not in _SEMANTIC_TOKEN:
            raise ThemeError(f"未知语义色 {semantic}；可用：{'、'.join(sorted(_SEMANTIC_TOKEN))}")
        token = _SEMANTIC_TOKEN[semantic]
        return AnsiStyle(fg=_ANSI_FG_BY_TOKEN[token], bg=_ANSI_BG_BY_TOKEN.get(token, ()))

    def style(self, state: str) -> AnsiStyle:
        """七态之一 → ANSI 样式。"""
        if state not in STATE_SEMANTIC:
            raise ThemeError(f"未知终端态 {state}；可用：{'、'.join(STATE_SEMANTIC)}")
        return self.style_for_semantic(STATE_SEMANTIC[state])

    def render(self, state: str, text: str) -> str:
        """按七态渲染一段文本。"""
        return self.style(state).wrap(text)

    def render_semantic(self, semantic: str, text: str) -> str:
        """按语义色渲染一段文本（位置码、命中原话、状态计数等）。"""
        return self.style_for_semantic(semantic).wrap(text)

    def render_state_label(self, product_state: str) -> str:
        """产品状态标签：文字 + 颜色双重承载。"""
        if product_state not in PRODUCT_STATE_LABEL:
            raise ThemeError(f"未知产品状态 {product_state}")
        label, semantic = PRODUCT_STATE_LABEL[product_state]
        if semantic == "inverse":
            # 降级态：反色底 + 反色字，横幅形态与行内标记区分得开。
            return AnsiStyle(
                fg=_ANSI_FG_BY_TOKEN["color.text.inverse"],
                bg=_ANSI_BG_BY_TOKEN["color.banner.degradedBg"],
            ).wrap(label)
        return self.render_semantic(semantic, label)

    def render_code(self, text: str) -> str:
        """位置码：主色（终点 > 起点）。"""
        return self.render_semantic("primary", text)

    def render_quote(self, text: str) -> str:
        """命中原话：次要色，但**不截断**（证据是立身之本）。"""
        return self.render_semantic("secondary", text)

    def render_banner(self, text: str) -> str:
        """降级横幅：深底 + 反色字。"""
        return AnsiStyle(
            fg=_ANSI_FG_BY_TOKEN["color.text.inverse"],
            bg=_ANSI_BG_BY_TOKEN["color.banner.degradedBg"],
        ).wrap(text)

    def render_block_line(self, segments: Sequence[str]) -> str:
        """把若干**已渲染**的片段拼成一行，底色贯穿整行。

        每个片段自带结尾的 ``\\x1b[0m`` 会把底色一起清掉，所以片段之间要把底色
        补回去 —— 否则摘要块会在第一段之后失去底色。
        """
        background = _ANSI_BG_BY_TOKEN["color.surface.subtle"]
        prefix = f"\x1b[{';'.join(background)}m"
        parts: list[str] = [prefix]
        for segment in segments:
            parts.append(segment)
            parts.append(prefix)
        parts.append("\x1b[0m")
        return "".join(parts)


def strip_ansi(text: str) -> str:
    """去掉 ANSI 转义序列，取纯文本（测试与宽度计算用）。"""
    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\x1b" and text.startswith("\x1b[", index):
            end = index + 2
            while end < length and text[end] not in "m":
                end += 1
            index = end + 1
            continue
        out.append(char)
        index += 1
    return "".join(out)


def display_width(text: str) -> int:
    """显示宽度：中日韩全角字符按 2 列算（终端对齐要按显示宽度，不能按字数）。"""
    width = 0
    for char in strip_ansi(text):
        if unicodedata.combining(char):
            continue
        width += 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
    return width


def pad_to(text: str, width: int) -> str:
    """按显示宽度右侧补空格（已含 ANSI 的文本也能对齐）。"""
    return text + " " * max(0, width - display_width(text))


# --------------------------------------------------------------------------
# 导出 xlsx 样式
# --------------------------------------------------------------------------

#: 列名 → 列宽令牌。其余文本列不设固定宽度，交给表格软件自适应
#: （见 docs/DESIGN.md §2.2：只有「命中原话」这类证据列固定宽度不收缩）。
XLSX_COLUMN_WIDTH_TOKEN: dict[str, str] = {
    "订单号": "xlsx.orderNoColumnWidth",
    "起点位置码": "xlsx.codeColumnWidth",
    "终点位置码": "xlsx.codeColumnWidth",
    "命中原话": "xlsx.quoteColumnWidth",
    "状态": "xlsx.statusColumnWidth",
    "置信": "xlsx.confidenceColumnWidth",
}

#: 数值列：右对齐 + 等宽字体 + 定点数字格式（xlsx 没有 tabular-nums，用等效实现）。
XLSX_NUMERIC_COLUMNS = frozenset({"置信"})

#: 等宽列：位置码 / 订单号 / 幂等键等，逐字符对齐便于比差异。
XLSX_MONO_COLUMNS = frozenset({"订单号", "起点位置码", "终点位置码", "置信"})

#: 产品状态 → 文字色令牌（用 ink 档，不用 base 档，见 MASTER.md §2.4）。
XLSX_STATE_COLOR_TOKEN: dict[str, str] = {
    "已指派": "color.success.ink",
    "歧义待确认": "color.warning.ink",
    "未处理": "color.danger.ink",
    "降级": "color.banner.degradedBg",
}


@dataclass(frozen=True)
class XlsxStyles:
    """导出 xlsx 的样式包：全部来自令牌，调用方不再写死任何色值与字号。"""

    header_font: Font
    header_fill: PatternFill
    header_alignment: Alignment
    body_font: Font
    mono_font: Font
    secondary_font: Font
    error_font: Font
    body_fill: PatternFill
    zebra_fill: PatternFill
    border: Border
    text_alignment: Alignment
    numeric_alignment: Alignment
    state_fonts: Mapping[str, Font]
    widths: Mapping[str, float]
    row_height: float
    header_height: float
    confidence_format: str
    numeric_format: str


def _argb(token_value: str) -> str:
    """把令牌里的 ``#RRGGBB`` 转成 openpyxl 要的 ARGB（``FFRRGGBB``）。

    只是格式转换，**色值仍然来自令牌真源**，代码里不出现任何色值字面量。
    """
    value = str(token_value).strip().lstrip("#")
    if len(value) == 6:
        return "FF" + value.upper()
    if len(value) == 8:
        return value.upper()
    raise ThemeError(f"颜色令牌取值 {token_value!r} 不是 #RRGGBB 也不是 #AARRGGBB")


def build_xlsx_styles(tokens: TokenSet) -> XlsxStyles:
    """按 ``docs/DESIGN.md`` 第二节把令牌装配成 openpyxl 样式包。"""
    border_side = Side(
        style="thin",
        color=_argb(tokens.require("xlsx.borderColor")),
    )
    border_width = tokens.require_number("xlsx.borderWidth")
    if border_width != 1:
        # 令牌真源被改成非 1 磅时按 hairline 处理，而不是悄悄换一套边框。
        border_side = Side(style="hair", color=_argb(tokens.require("xlsx.borderColor")))

    header_font = Font(
        name=tokens.require("xlsx.bodyFontName"),
        size=tokens.require_number("xlsx.headerFontSizePt"),
        bold=tokens.require_bool("xlsx.headerBold"),
        color=_argb(tokens.require("xlsx.headerFontColor")),
    )
    body_font = Font(
        name=tokens.require("xlsx.bodyFontName"),
        size=tokens.require_number("xlsx.bodyFontSizePt"),
        color=_argb(tokens.require("xlsx.bodyFontColor")),
    )
    mono_font = Font(
        name=tokens.require("xlsx.monoFontName"),
        size=tokens.require_number("xlsx.monoFontSizePt"),
        color=_argb(tokens.require("xlsx.bodyFontColor")),
    )
    secondary_font = Font(
        name=tokens.require("xlsx.bodyFontName"),
        size=tokens.require_number("xlsx.bodyFontSizePt"),
        color=_argb(tokens.require("color.text.secondary")),
    )
    error_font = Font(
        name=tokens.require("xlsx.bodyFontName"),
        size=tokens.require_number("xlsx.bodyFontSizePt"),
        bold=True,
        color=_argb(tokens.require("color.danger.ink")),
    )

    state_fonts: dict[str, Font] = {}
    for label, token_name in XLSX_STATE_COLOR_TOKEN.items():
        state_fonts[label] = Font(
            name=tokens.require("xlsx.bodyFontName"),
            size=tokens.require_number("xlsx.bodyFontSizePt"),
            bold=True,
            color=_argb(tokens.require(token_name)),
        )

    widths: dict[str, float] = {}
    for column, token_name in XLSX_COLUMN_WIDTH_TOKEN.items():
        widths[column] = tokens.require_number(token_name)

    return XlsxStyles(
        header_font=header_font,
        header_fill=PatternFill(fill_type="solid", fgColor=_argb(tokens.require("xlsx.headerFill"))),
        header_alignment=Alignment(
            horizontal=tokens.require("xlsx.textAlign"),
            vertical="center",
            wrap_text=True,
        ),
        body_font=body_font,
        mono_font=mono_font,
        secondary_font=secondary_font,
        error_font=error_font,
        body_fill=PatternFill(fill_type="solid", fgColor=_argb(tokens.require("color.surface.base"))),
        zebra_fill=PatternFill(fill_type="solid", fgColor=_argb(tokens.require("color.surface.sunken"))),
        border=Border(left=border_side, right=border_side, top=border_side, bottom=border_side),
        text_alignment=Alignment(horizontal=tokens.require("xlsx.textAlign"), vertical="center"),
        numeric_alignment=Alignment(horizontal=tokens.require("xlsx.numericAlign"), vertical="center"),
        state_fonts=state_fonts,
        widths=widths,
        row_height=tokens.require_number("xlsx.rowHeightPt"),
        header_height=tokens.require_number("xlsx.headerHeightPt"),
        confidence_format=tokens.require("xlsx.confidenceFormat"),
        numeric_format=tokens.require("xlsx.numericFormat"),
    )


def apply_column_widths(worksheet, styles: XlsxStyles, columns: Sequence[str]) -> None:
    """按令牌设置列宽：有令牌的列固定宽度，其余列交给表格软件自适应。"""
    for index, column in enumerate(columns, start=1):
        letter = worksheet.cell(row=1, column=index).column_letter
        dimension = worksheet.column_dimensions[letter]
        width = styles.widths.get(column)
        if width is None:
            dimension.bestFit = True
        else:
            dimension.width = width
