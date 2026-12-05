"""T6 字段规范校验：缺 code / 缺 tree_version / level 非法显式报错。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_locate.models import Assignment, AssignState, QuoteSpan, SpaceNode


def test_缺_code_报错():
    with pytest.raises(ValidationError):
        SpaceNode(code="", name="外科楼", level="building", tree_version="V1")


def test_缺_tree_version_报错():
    with pytest.raises(ValidationError):
        SpaceNode(code="BLD-1", name="外科楼", level="building", tree_version="")


def test_level_非法报错():
    with pytest.raises(ValidationError):
        SpaceNode(code="X", name="X", level="basement", tree_version="V1")


def test_status_非法报错():
    with pytest.raises(ValidationError):
        SpaceNode(code="X", name="X", level="room", tree_version="V1", status="unknown")


def test_assigned_缺锚点或版本报错():
    with pytest.raises(ValidationError):
        Assignment(order_no="O1", endpoint="start", state=AssignState.ASSIGNED,
                   code="BLD-1", tree_version="V1")  # 缺 quote_span
    with pytest.raises(ValidationError):
        Assignment(order_no="O1", endpoint="start", state=AssignState.ASSIGNED,
                   code="BLD-1", quote_span=QuoteSpan(start=0, end=2, text="外科"))  # 缺版本


def test_assigned_三要素齐全可构造():
    a = Assignment(order_no="O1", endpoint="start", state=AssignState.ASSIGNED,
                   code="BLD-1", tree_version="V1",
                   quote_span=QuoteSpan(start=0, end=2, text="外科"))
    assert a.state == AssignState.ASSIGNED
