"""受限候选集指派（判定引擎 13/17）。

源产品 assign_agent.py 的 ANSWER_PATTERN：答案只能是候选 ID。本轮硬边界语义：
越界 ID → unprocessed（不猜、不映射到相似码）；同层 ≥2 个 ID → ambiguous；
空列表 → unprocessed（拒答），错误码区分越界与拒答。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import SpaceLevel, SpaceTree

OUT_OF_CANDIDATES = "REASON_OUT_OF_CANDIDATES"
EMPTY_ANSWER = "REASON_EMPTY_ANSWER"
MULTI_SAME_LEVEL = "ambiguous"


@dataclass
class AssignDecision:
    verdict: str            # assigned / ambiguous / unprocessed
    code: str = ""
    reason_code: str = ""
    out_of_range: list[str] | None = None
    reason: str = ""


def decide_from_ids(
    ids: list[str], candidates: list[str], tree: SpaceTree
) -> AssignDecision:
    """在受限候选集内做指派判定。

    ``ids`` 是解析出的候选 ID（来自模型或规则）；``candidates`` 是本批候选集。
    """
    cand_set = set(candidates)
    if not ids:
        return AssignDecision("unprocessed", reason_code=EMPTY_ANSWER,
                              reason="判定未给出任何候选，拒答")

    out = [i for i in ids if i not in cand_set]
    if out:
        return AssignDecision("unprocessed", reason_code=OUT_OF_CANDIDATES,
                              out_of_range=out,
                              reason="返回了候选集之外的位置码，拒绝猜测：" + "、".join(out))

    in_set = [i for i in ids if i in cand_set]
    # 取最深层的 ID；若同层 ≥2 个 → 歧义
    def depth(code: str) -> int:
        node = tree.nodes.get(code)
        return node.level.depth if node else -1

    deepest = max((depth(i) for i in in_set), default=-1)
    top = [i for i in in_set if depth(i) == deepest]
    if len(top) > 1:
        return AssignDecision(MULTI_SAME_LEVEL,
                              reason="同层命中多个位置码，拒绝指派：" + "、".join(sorted(top)))
    return AssignDecision("assigned", code=top[0], reason=f"命中 {top[0]}")
