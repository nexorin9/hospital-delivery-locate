"""确定性原话回指：把指派结论落到原话的位置偏移上，机器可校验。

回指的规则只有一条：**偏移切出来的子串必须与记录的原文逐字符相等**。
偏移由归一化时建立的「归一位置 → 原文字符下标」映射算出来，因此
「312 房」（原文带空格）与「312房」（台账标准名）这类差异不会破坏回指，
但锚点仍落在原文真实位置上。
"""

from __future__ import annotations

from ..models import QuoteSpan

#: 归一时丢弃的空白字符（含全角空格）。
_IGNORED_WHITESPACE = " \t　\r\n"


def _to_halfwidth(ch: str) -> str:
    """全角字符转半角（院内导出表里全角数字/字母很常见）。"""
    code = ord(ch)
    if 0xFF01 <= code <= 0xFF5E:
        return chr(code - 0xFEE0)
    if code == 0x3000:
        return " "
    return ch


def normalize_with_index(text: str) -> tuple[str, list[int]]:
    """归一化文本，并保留「归一位置 → 原文字符下标」映射。

    归一规则：全角转半角、丢弃所有空白字符。其余字符（中文、字母、数字、
    标点）一律保留，不做大小写折叠——大小写折叠交给别名索引那一层。
    """
    chars: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        converted = _to_halfwidth(ch)
        if converted in _IGNORED_WHITESPACE:
            continue
        chars.append(converted)
        index.append(i)
    return "".join(chars), index


def normalize(text: str) -> str:
    """只取归一化后的文本。"""
    return normalize_with_index(text)[0]


def find_span(text: str, token: str, field: str = "") -> QuoteSpan | None:
    """在原话中定位 ``token``，返回原文字符偏移。

    命中规则：归一后 ``token`` 是原话归一文本的子串。找不到返回 ``None``。
    """
    if not text or not token:
        return None
    norm_text, index = normalize_with_index(text)
    norm_token, _ = normalize_with_index(token)
    if not norm_token:
        return None
    pos = norm_text.find(norm_token)
    if pos < 0:
        return None
    start = index[pos]
    end = index[pos + len(norm_token) - 1] + 1
    return QuoteSpan(start=start, end=end, text=text[start:end], field=field)


def verify_quote_span(text: str, span: QuoteSpan | None) -> bool:
    """回指校验：偏移切出的子串必须与 ``span.text`` 逐字符相等。

    越界、空锚点、子串不等，一律判为校验失败 —— 缺锚点不得标 ``assigned``。
    """
    if span is None:
        return False
    if span.start < 0 or span.end > len(text) or span.start >= span.end:
        return False
    return text[span.start : span.end] == span.text
