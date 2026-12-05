"""T6 状态机：六态合法迁移 + 三条例外路径被拒 + 稳定错误码。"""

from __future__ import annotations

import pytest

from delivery_locate.errors import ErrorCode, reason_text
from delivery_locate.models import (
    ALLOWED_TRANSITIONS, AssignState, IllegalTransitionError, can_transition, transition,
)


def test_六态齐备():
    assert {s.value for s in AssignState} == {
        "assigned", "ambiguous", "unprocessed", "confirmed", "written_back",
        "pending_writeback",
    }


def test_合法迁移表():
    assert can_transition(AssignState.ASSIGNED, AssignState.CONFIRMED)
    assert can_transition(AssignState.CONFIRMED, AssignState.WRITTEN_BACK)
    assert can_transition(AssignState.AMBIGUOUS, AssignState.CONFIRMED)
    assert can_transition(AssignState.UNPROCESSED, AssignState.ASSIGNED)
    assert can_transition(AssignState.ASSIGNED, AssignState.PENDING_WRITEBACK)
    assert can_transition(AssignState.PENDING_WRITEBACK, AssignState.WRITTEN_BACK)


@pytest.mark.parametrize("src,dst", [
    (AssignState.UNPROCESSED, AssignState.WRITTEN_BACK),
    (AssignState.AMBIGUOUS, AssignState.WRITTEN_BACK),
    (AssignState.ASSIGNED, AssignState.WRITTEN_BACK),  # 跳过人工确认
])
def test_三条例外路径被拒(src, dst):
    with pytest.raises(IllegalTransitionError) as exc:
        transition(src, dst)
    assert exc.value.code == "STATE_TRANSITION_ILLEGAL"
    assert src.value in str(exc.value) and dst.value in str(exc.value)


def test_迁移函数合法路径返回结果():
    assert transition(AssignState.ASSIGNED, AssignState.CONFIRMED) == AssignState.CONFIRMED


def test_错误码在码表内且文案是人话():
    assert ErrorCode.SPACE_FETCH_INCOMPLETE.value == "SPACE_FETCH_INCOMPLETE"
    assert "请" in reason_text("REASON_EMPTY_TEXT")
    assert "不可判定" in reason_text("REASON_TIME_VAGUE")
