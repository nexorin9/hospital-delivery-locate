"""兄弟节点硬负样本注入（判定引擎 6/17）。

源产品 code_trie.py `get_hard_negatives_for_code`：取该码 children ＋ 其父节点
children（同父兄弟）。本轮改写成「同父兄弟位置节点注入候选集」，逼判定走路径而
不是名字相似。负样本来自台账真实节点，不是随机造的。
"""

from __future__ import annotations

from difflib import SequenceMatcher

from ..models import SpaceTree

HARD_NEGATIVE_ROLE = "hard_negative"


def same_parent_siblings(tree: SpaceTree, code: str) -> list[str]:
    """同父兄弟（父节点 children 减去自身，仅 active）。"""
    node = tree.nodes.get(code)
    if node is None or not node.parent_code:
        return []
    return [
        sib.code for sib in tree.children(node.parent_code)
        if sib.code != code and sib.status == "active" and not sib.orphan
    ]


def hard_negatives(
    tree: SpaceTree, code: str, limit: int = 3
) -> list[tuple[str, float]]:
    """为候选码取同父兄弟并按「层级同、名称相似度高」排序取前 N。

    返回 ``(code, similarity)``；同父兄弟不足时用父级 children 补齐，仍不足则不硬凑。
    本体永不出现在结果里。
    """
    siblings = same_parent_siblings(tree, code)
    if not siblings:
        parent = tree.nodes.get(code)
        if parent and parent.parent_code:
            siblings = [
                sib.code for sib in tree.children(parent.parent_code)
                if sib.code != code and sib.status == "active"
            ]
    scored: list[tuple[str, float]] = []
    node = tree.nodes.get(code)
    name = node.name if node else ""
    for sib_code in siblings:
        sib = tree.nodes.get(sib_code)
        if sib is None or sib.code == code:
            continue
        sim = SequenceMatcher(None, name, sib.name).ratio()
        scored.append((sib_code, round(sim, 4)))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return scored[:limit]
