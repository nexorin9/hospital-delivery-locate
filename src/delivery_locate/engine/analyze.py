"""术语抽取（判定引擎 10/17）。

抽取楼栋 / 楼层 / 科室 / 房间四类空间术语，每条带原文字符偏移；受控输出，
去重排序。偏移必须能在原话里原样切出同一段（回指校验），支撑规则 R3。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import SpaceTree
from .locate import find_span, normalize

# 楼层四种写法：3F / 3层 / 三楼 / 3 楼
_FLOOR_RE = re.compile(r"(?:\d+|[一二三四五六七八九十]+)\s*(?:F|层|楼)")
# 房间两种写法：3-12 / 312房（房间号单独出现，避免与电话号混淆）
_ROOM_RE = re.compile(r"\d{1,2}\s*[-—]\s*\d{1,3}\s*房?|\d{2,4}\s*房")


@dataclass(frozen=True)
class Term:
    type: str          # building / floor / department / room
    text: str
    span_start: int
    span_end: int

    def as_dict(self) -> dict:
        return {
            "type": self.type, "text": self.text,
            "span_start": self.span_start, "span_end": self.span_end,
        }


def _extract_from_tree(text: str, tree: SpaceTree) -> list[Term]:
    """用规则词典（院内楼栋/科室标准名与别名）在原话里定位术语。"""
    out: list[Term] = []
    norm_text = normalize(text)
    seen_spans: set[tuple[int, int]] = set()
    level_to_type = {
        "campus": "building", "building": "building",
        "floor": "floor", "department": "department", "room": "room",
    }
    for node in tree.active_nodes():
        for token in [node.name, *node.aliases]:
            if not token or normalize(token) not in norm_text:
                continue
            span = find_span(text, token)
            if span is None or (span.start, span.end) in seen_spans:
                continue
            seen_spans.add((span.start, span.end))
            out.append(Term(level_to_type.get(node.level.value, "department"),
                            span.text, span.start, span.end))
    return out


def _extract_by_regex(text: str) -> list[Term]:
    out: list[Term] = []
    for regex, typ in ((_FLOOR_RE, "floor"), (_ROOM_RE, "room")):
        for m in regex.finditer(text):
            raw = m.group(0)
            # 电话号码段（连续 ≥7 位数字）里的房间号不取。
            if typ == "room" and re.search(r"\d{7,}", text[max(0, m.start()-6):m.end()+6]):
                continue
            out.append(Term(typ, raw, m.start(), m.end()))
    return out


def extract_terms(text: str, tree: SpaceTree | None = None) -> list[Term]:
    """四类术语抽取；去重按 (type, span_start, span_end)，按起点排序。

    无术语的描述返回空列表而非抛错。
    """
    if not text or not text.strip():
        return []
    raw = _extract_from_tree(text, tree) if tree is not None else []
    raw += _extract_by_regex(text)
    best: dict[tuple[str, int, int], Term] = {}
    for term in raw:
        best.setdefault((term.type, term.span_start, term.span_end), term)
    return sorted(best.values(), key=lambda t: (t.span_start, t.type))


def components_from_terms(terms: list[Term]) -> dict[str, list[str]]:
    """转成一致性校验用的分量字典。"""
    out: dict[str, list[str]] = {}
    for term in terms:
        out.setdefault(term.type, []).append(term.text)
    return out
