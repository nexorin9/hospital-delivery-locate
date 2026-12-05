"""文案真源：终端与导出表格**共用一份**人话文案。

空态 / 错态 / 降级态 / 拒答态的措辞在 ``docs/ui-stack.md`` 决策五里定死，
终端与 xlsx 两侧都从这里取，避免出现「终端说一套、表里写另一套」。

**文案纪律**：

* 空态必须给**下一步动作**，不写「No data」；
* 错态必须给**稳定错误码** + 处置动作，不写「校验失败」；
* 状态必须**文字 + 颜色**双重承载（本模块只管文字，颜色在 ``theme.py``）。
"""

from __future__ import annotations

#: 空态：本批没有待指派的配送单。
EMPTY_INBOX = "本批没有待指派的配送单（inbox 为空）"

#: 空态模板：本批全部命中，无歧义无未处理（{} 填单数）。
ALL_MATCHED_TEMPLATE = "本批 {count} 单全部命中，无歧义、无未处理"

#: 错态：候选集取数不完整，已拒绝跑批（{} 填具体原因）。
FETCH_INCOMPLETE_TEMPLATE = "候选集取数不完整，已拒绝跑批：{reason}"

#: 错态默认原因（空间资产接口第 3 页超时，重试 2 次仍失败）。
FETCH_INCOMPLETE_REASON = "空间资产接口第 3 页超时（重试 2 次仍失败）"

#: 降级态：模型不可达，已降级为精确匹配。
DEGRADED = (
    "模型不可达，已降级为精确匹配；本批只产出唯一精确命中，"
    "其余标未处理；本批禁止提交"
)

#: 拒答态模板：同层命中多个节点，拒绝指派（{} 填被排除的节点路径）。
AMBIGUOUS_TEMPLATE = "命中 {count} 个同层节点，拒绝指派：{paths}"

#: 拒答态默认样例（与 docs/ui-stack.md 决策五逐字一致）。
AMBIGUOUS_EXAMPLE_PATHS = "住院楼/2F/儿科、门诊楼/2F/儿科"

#: 空态的下一步动作（调度员看完知道该做什么）。
EMPTY_NEXT_ACTION = "把当班配送单导出表放进 inbox/<日期>/ 后重跑 batch"

#: 错态的下一步动作。
ERROR_NEXT_ACTION = "补齐取数后重跑 batch；本批未产出任何指派，不会写回"

#: 降级态的下一步动作。
DEGRADED_NEXT_ACTION = "恢复模型服务后重跑本批；当前批次禁止提交"


def all_matched(count: int) -> str:
    """本批全部命中的空态文案。"""
    return ALL_MATCHED_TEMPLATE.format(count=count)


def fetch_incomplete(reason: str = FETCH_INCOMPLETE_REASON) -> str:
    """取数不完整的错态文案。"""
    return FETCH_INCOMPLETE_TEMPLATE.format(reason=reason)


def ambiguous(count: int, paths: str = AMBIGUOUS_EXAMPLE_PATHS) -> str:
    """同层多解的拒答文案。"""
    return AMBIGUOUS_TEMPLATE.format(count=count, paths=paths)
