"""长文本切段与一格多地址拆分（判定引擎 16/17）。

源产品 Segmenter 家族改写：先正则定位地址片段，再按长度窗口兜底；一格多地址
拆成多段，每段独立指派、共享 order_no、端点序号不同；房间号列表不误切。
"""

from __future__ import annotations

from dataclasses import dataclass

from .analyze import Term, extract_terms
from .locate import find_span

LONG_TEXT = 120


@dataclass(frozen=True)
class Segment:
    text: str
    start: int
    end: int
    no: int


#: 地址之间的显式分隔符（分号族）；顿号/逗号属房间号列表，不在此列。
_ADDRESS_SEPARATORS = "；;"


def split_addresses(text: str, terms: list[Term] | None = None) -> list[Segment]:
    """一格多地址拆分：显式分隔符（分号）切段；房间号列表（顿号/逗号）不拆。

    每段都能回指原话对应偏移，互不重叠。无分隔符但有术语时按「楼栋起点」切
    （多个完整地址连用），仍无则整段返回。
    """
    if not text or not text.strip():
        return []
    segments: list[Segment] = []

    # 优先按显式分隔符切（保留偏移）。
    pieces: list[tuple[int, int]] = []
    start = 0
    for i, ch in enumerate(text):
        if ch in _ADDRESS_SEPARATORS:
            end = i
            if end > start:
                pieces.append((start, end))
            start = i + 1
    if start < len(text):
        pieces.append((start, len(text)))

    if len(pieces) > 1:
        for no, (a, b) in enumerate(pieces):
            seg_text = text[a:b].strip()
            off = a + (len(text[a:b]) - len(text[a:b].lstrip()))
            end_off = off + len(seg_text)
            if seg_text:
                segments.append(Segment(text=seg_text, start=off, end=end_off, no=no))
    else:
        # 无分隔符：按楼栋级术语起点切多个连用地址。
        terms = terms if terms is not None else extract_terms(text)
        building_starts = sorted({t.span_start for t in terms if t.type == "building"})
        boundaries = [0] + [s for s in building_starts if 0 < s < len(text)]
        for no, b in enumerate(boundaries):
            end = boundaries[no + 1] if no + 1 < len(boundaries) else len(text)
            if end > b:
                segments.append(Segment(text=text[b:end], start=b, end=end, no=no))

    if not segments:
        return [Segment(text=text, start=0, end=len(text), no=0)]
    # 回指校验：每段子串必须与原话对应偏移逐字符相等。
    for seg in segments:
        assert text[seg.start:seg.end] == seg.text
    return segments


def window_fallback(text: str, size: int = LONG_TEXT) -> list[Segment]:
    """超长备注按长度窗口兜底切段（无地址术语时）。"""
    if len(text) <= size:
        return [Segment(text=text, start=0, end=len(text), no=0)]
    return [
        Segment(text=text[i:i+size], start=i, end=min(i+size, len(text)), no=n)
        for n, i in enumerate(range(0, len(text), size))
    ]
