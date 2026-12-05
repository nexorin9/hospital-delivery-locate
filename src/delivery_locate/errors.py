"""稳定错误码表（唯一真源）。

所有失败路径只报这里定义的码；日志、CLI 退出、导出包、审计 json 共用同一份，
避免「同一类错误在不同表面叫不同名字」。码名与 spec.md §6 可观测性一节一致。
"""

from __future__ import annotations

from enum import Enum


class ErrorCode(str, Enum):
    SPACE_FETCH_INCOMPLETE = "SPACE_FETCH_INCOMPLETE"
    SCHEMA_FIELD_RENAMED = "SCHEMA_FIELD_RENAMED"
    TREE_AMBIGUOUS_SOURCE = "TREE_AMBIGUOUS_SOURCE"
    MODEL_UNREACHABLE = "MODEL_UNREACHABLE"
    WB_CONFLICT_409 = "WB_CONFLICT_409"
    WB_VERSION_422 = "WB_VERSION_422"
    WB_RETRY_EXHAUSTED = "WB_RETRY_EXHAUSTED"
    CONFIRM_MISSING = "CONFIRM_MISSING"
    LAYER_STRUCTURE = "LAYER_STRUCTURE"
    LAYER_DICTIONARY = "LAYER_DICTIONARY"
    LAYER_CONSISTENCY = "LAYER_CONSISTENCY"
    # 判定层内部原因码（未处理清单逐条给出，供文案映射）
    REASON_EMPTY_TEXT = "REASON_EMPTY_TEXT"
    REASON_ZERO_HIT = "REASON_ZERO_HIT"
    REASON_OUT_OF_CANDIDATES = "REASON_OUT_OF_CANDIDATES"
    REASON_EMPTY_ANSWER = "REASON_EMPTY_ANSWER"
    REASON_TIME_VAGUE = "REASON_TIME_VAGUE"
    REASON_NEED_WARD = "REASON_NEED_WARD"
    REASON_CROSS_CAMPUS = "REASON_CROSS_CAMPUS"
    REASON_PARSE_FAILED = "REASON_PARSE_FAILED"
    REASON_NO_ANCHOR = "REASON_NO_ANCHOR"


#: 判不了原因码 → 调度员看得懂的人话（不是代码常量直接上屏）。
REASON_TEXT: dict[str, str] = {
    "REASON_EMPTY_TEXT": "起终点描述为空，无法定位位置，请补齐配送单描述",
    "REASON_ZERO_HIT": "地址描述未命中台账里任何在册位置，请核对台账或改描述",
    "REASON_OUT_OF_CANDIDATES": "模型返回了候选集之外的位置码，已拒绝猜测",
    "REASON_EMPTY_ANSWER": "判定未给出任何候选，无法指派，请人工确认",
    "REASON_TIME_VAGUE": "「标本快到了」类时间模糊描述不可判定位置，请补具体科室",
    "REASON_NEED_WARD": "只写到病区级，同一楼层有多个病区，请写具体病区",
    "REASON_CROSS_CAMPUS": "跨院区同号房间且路径不全，不可判定，请写院区与楼栋",
    "REASON_PARSE_FAILED": "判定结果无法解析，已拒答，请重跑或人工确认",
    "REASON_NO_ANCHOR": "无法回指原话证据，缺锚点不得标已指派",
}


def reason_text(code: str) -> str:
    """原因码到人话；未登记的码给兜底文案，不抛异常。"""
    return REASON_TEXT.get(code, "该行暂不可自动判定，请人工确认")
