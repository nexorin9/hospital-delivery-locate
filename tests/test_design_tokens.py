"""设计令牌层自检：真源唯一、两侧不漂移、对比度达标。

这一层是 Task 3（终端与导出表格灰度骨架）的地基，所以先把「令牌本身对不对」
写成可复核的断言，而不是靠人肉比对。

校验项：
1. ``design-system/tokens.json`` 可解析，叶子令牌齐全（中性层 / 主色 / 语义四色 / 字体 /
   字号 / 间距 / 圆角 / 阴影 / 动效四档 / 尺寸 / xlsx 段）。
2. ``design-system/tokens.css`` 的每个 ``:root`` 变量都能一一对应到 JSON 同名令牌，
   且取值逐字相等 —— 杜绝「只改了 CSS 没改真源」。
3. 语义四色齐备，每色 base / ink / surface 三档俱全；ink 在自己 surface 上
   对比度 ≥ 4.5:1（正文门槛），base 只作图形用。
4. 动效四档为 120 / 180 / 240 / 320ms；字号一律 rem（无 px 字号）。
5. 令牌层不含 emoji 当图标；``docs/DESIGN.md`` 同时给出终端 ANSI 与导出 xlsx 两张映射表。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
TOKENS_JSON = PROJECT / "design-system" / "tokens.json"
TOKENS_CSS = PROJECT / "design-system" / "tokens.css"
MASTER_MD = PROJECT / "design-system" / "MASTER.md"
DESIGN_MD = PROJECT / "docs" / "DESIGN.md"

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF]"
)


def _flatten(node, prefix=""):
    """把 DTCG 树折成 {点号路径: 叶子值}。"""
    out: dict[str, object] = {}
    if isinstance(node, dict) and "$value" in node:
        out[prefix] = node["$value"]
    elif isinstance(node, dict):
        for key, value in node.items():
            if key.startswith("$"):
                continue
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
    return out


def _kebab(text: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", text).lower()


@pytest.fixture(scope="module")
def tokens() -> dict[str, object]:
    assert TOKENS_JSON.exists(), "令牌真源 design-system/tokens.json 不存在"
    return _flatten(json.loads(TOKENS_JSON.read_text(encoding="utf-8")))


def _relative_luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(fg: str, bg: str) -> float:
    l1, l2 = _relative_luminance(fg), _relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


# --- 1. 真源结构 -------------------------------------------------------------


def test_令牌真源可解析且叶子数达标(tokens):
    assert len(tokens) >= 100, f"叶子令牌只有 {len(tokens)} 个，令牌层被写薄了"


@pytest.mark.parametrize(
    "path",
    [
        "color.surface.base",
        "color.surface.subtle",
        "color.border.hairline",
        "color.text.primary",
        "color.text.secondary",
        "color.text.placeholder",
        "color.primary.base",
        "color.primary.surface",
        "font.sans",
        "font.mono",
        "text.base",
        "text.numeric",
        "space.4",
        "radius.md",
        "shadow.card",
        "dur.1",
        "dur.4",
        "ease.enter",
        "size.tableRowHeight",
        "size.tablePageSize",
        "xlsx.headerFill",
        "xlsx.rowHeightPt",
        "xlsx.quoteColumnWidth",
    ],
)
def test_关键令牌存在(tokens, path):
    assert path in tokens, f"缺关键令牌 {path}"


def test_所有颜色令牌都是合法hex(tokens):
    for path, value in tokens.items():
        if path.startswith("color.") or path.startswith("xlsx."):
            if isinstance(value, str) and value.startswith("#"):
                assert HEX_RE.match(value), f"{path} 的色值不合法：{value}"


# --- 2. CSS 与真源不漂移 -----------------------------------------------------


def test_css变量与真源逐名逐值一致(tokens):
    css = TOKENS_CSS.read_text(encoding="utf-8")
    root_block = css.split(":root {", 1)[1].split("\n}", 1)[0]
    css_vars = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", root_block))
    assert css_vars, "tokens.css 的 :root 块是空的"

    by_dash = {
        "-".join(_kebab(part) for part in path.split(".")): value
        for path, value in tokens.items()
    }
    missing, mismatched = [], []
    for name, raw in css_vars.items():
        key = name[2:]
        if key not in by_dash:
            missing.append(name)
        elif str(by_dash[key]) != raw.strip():
            mismatched.append((name, raw.strip(), by_dash[key]))
    assert not missing, f"CSS 变量在真源里没有对应令牌：{missing}"
    assert not mismatched, f"CSS 与真源取值不一致：{mismatched}"


def test_css无px字号且有焦点态与降级块():
    css = TOKENS_CSS.read_text(encoding="utf-8")
    # 注释不参与判定：先把 /* */ 剥掉，避免文档里提到某个属性名被当成声明
    declarations = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert not re.search(r"font-size\s*:\s*\d+px", declarations), "字号必须走 rem"
    assert ":focus-visible" in declarations, "缺焦点可见样式"
    assert "prefers-reduced-motion" in declarations, "缺动效降级块"
    assert "tabular-nums" in declarations, "数值列缺等宽数字"
    assert not re.search(r"outline\s*:\s*none", declarations), "禁止清空 outline"


# --- 3. 语义四色与对比度 -----------------------------------------------------


@pytest.mark.parametrize("semantic", ["success", "warning", "danger", "info"])
def test_语义四色齐备且三档俱全(tokens, semantic):
    for tier in ("base", "ink", "surface"):
        path = f"color.{semantic}.{tier}"
        assert path in tokens, f"缺 {path}"


@pytest.mark.parametrize("semantic", ["success", "warning", "danger", "info"])
def test_语义色ink在自己surface上达正文对比度(tokens, semantic):
    ink = tokens[f"color.{semantic}.ink"]
    surface = tokens[f"color.{semantic}.surface"]
    ratio = _contrast(ink, surface)
    assert ratio >= 4.5, f"{semantic} 的 ink 在 surface 上只有 {ratio:.2f}:1，未达 4.5:1"


def test_正文与次要文字在白底上达对比度(tokens):
    for path in ("color.text.primary", "color.text.secondary"):
        ratio = _contrast(tokens[path], tokens["color.surface.base"])
        assert ratio >= 4.5, f"{path} 在白底只有 {ratio:.2f}:1"


def test_位置码主色在白底上达对比度(tokens):
    ratio = _contrast(tokens["color.primary.base"], tokens["color.surface.base"])
    assert ratio >= 4.5, f"主色只有 {ratio:.2f}:1"


def test_主色不被用作大面积背景(tokens):
    """基线硬约束：不要给主色配大面积背景 —— 表面色不得等于主色。"""
    assert tokens["color.surface.base"] != tokens["color.primary.base"]
    assert tokens["color.surface.subtle"] != tokens["color.primary.base"]


# --- 4. 动效与字号阶梯 -------------------------------------------------------


def test_动效四档与基线一致(tokens):
    assert [tokens[f"dur.{i}"] for i in (1, 2, 3, 4)] == ["120ms", "180ms", "240ms", "320ms"]


def test_字号阶梯递增且用rem(tokens):
    sizes = [tokens[f"text.{k}"] for k in ("2xs", "xs", "sm", "base", "lg", "xl", "2xl", "3xl")]
    assert all(s.endswith("rem") for s in sizes), "字号必须用 rem"
    assert sizes == sorted(sizes, key=lambda s: float(s.removesuffix("rem"))), "字号阶梯必须递增"


def test_间距是四的倍数(tokens):
    for path, value in tokens.items():
        if path.startswith("space.") and path != "space.0":
            px = int(str(value).removesuffix("px"))
            assert px % 4 == 0, f"{path} = {value}，不是 4 基数"


# --- 5. 交付物纪律 -----------------------------------------------------------


def test_令牌层不含emoji(tokens):
    for path in (TOKENS_JSON, TOKENS_CSS, MASTER_MD):
        assert not EMOJI_RE.findall(path.read_text(encoding="utf-8")), f"{path.name} 含 emoji"


def test_master与design两文件就位且含两张映射表():
    master = MASTER_MD.read_text(encoding="utf-8")
    design = DESIGN_MD.read_text(encoding="utf-8")
    assert "禁用场景" in master, "MASTER.md 缺每档令牌的禁用场景"
    assert "令牌 → 终端 ANSI 映射" in design, "DESIGN.md 缺终端 ANSI 映射表"
    assert "令牌 → 导出 xlsx 样式映射" in design, "DESIGN.md 缺导出 xlsx 样式映射表"
    for token in ("--color-primary-base", "xlsx.headerFill", "xlsx.quoteColumnWidth"):
        assert token in design, f"DESIGN.md 未引用令牌 {token}"
