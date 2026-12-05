"""原话回指校验：每条指派都要能机器校验地指回原话同一处。

这是本产品与「人工翻台账」的根本差别 —— 指派不是一句结论，而是一段**可以被
机器核对**的原文位置。所以这里的断言全是等值比较，不是目检。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_locate.engine.locate import find_span, normalize, verify_quote_span
from delivery_locate.engine.pipeline import run_batch
from delivery_locate.models import AssignState, QuoteSpan

SAMPLES = Path(__file__).parent / "samples"


def test_命中原话能回指原文同一处():
    """样例跑批后，每条已指派的锚点切出来的子串必须与记录逐字符相等。"""
    result = run_batch(SAMPLES, Path(__file__).parent.parent / "out" / "_test_locate")
    assigned = [a for a in result.assignments if a.state == AssignState.ASSIGNED]
    assert assigned, "样例里应当至少有一条已指派"

    for item in assigned:
        span = item.quote_span
        assert span is not None, f"{item.order_no} {item.endpoint} 缺原话锚点"
        assert verify_quote_span(item.source_text, span) is True
        assert item.source_text[span.start : span.end] == span.text
        assert span.text and span.text in item.source_text


def test_锚点被篡改即校验失败():
    """偏移与原文对不上时，回指校验必须判失败（缺锚点不得标已指派）。"""
    text = "外科楼 3 层 普外二病区 312 房"
    span = QuoteSpan(start=0, end=7, text="外科楼 3 层")
    assert verify_quote_span(text, span) is True

    tampered = QuoteSpan(start=0, end=7, text="外科楼3层")  # 去掉了空格
    assert verify_quote_span(text, tampered) is False

    out_of_range = QuoteSpan(start=100, end=120, text="越界")
    assert verify_quote_span(text, out_of_range) is False

    assert verify_quote_span(text, None) is False


def test_归一化不影响锚点落位():
    """原文带空格、台账标准名不带空格时，锚点仍要落在原文真实位置上。"""
    text = "外科楼 3 层 普外二病区 312 房"
    span = find_span(text, "312房")
    assert span is not None
    assert span.text == "312 房"
    assert text[span.start : span.end] == span.text
    assert normalize(text) == "外科楼3层普外二病区312房"


def test_全角数字也能定位():
    text = "内科楼１层"
    span = find_span(text, "内科楼1层")
    assert span is not None
    assert text[span.start : span.end] == "内科楼１层"


@pytest.mark.parametrize("token", ["", "   ", "不存在的地址"])
def test_定位不到时返回空锚点(token):
    assert find_span("外科楼 3 层", token) is None
