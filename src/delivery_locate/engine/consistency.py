"""路径不一致标记（判定引擎 9/17）。

对应 spec.md §5「判不了」清单第 3 条：配送单写错楼栋时，本产品只检出
「路径与楼栋字段不一致」并标 suspect、交人工，不判谁对。

做法：先抽出原话命中的节点（按级别），再与候选路径逐级比对；任一级原话命中的
节点 ≠ 候选路径该级节点，即产出不一致明细。不一致且候选唯一 → assigned+suspect；
不一致且多解 → ambiguous。评测口径把 suspect 视作「交人工=拒答」。
"""

from __future__ import annotations

from ..models import SpaceLevel, SpaceTree
from .locate import find_span, normalize


def mention_nodes(text: str, tree: SpaceTree) -> dict[str, set[str]]:
    """抽取原话命中的节点（按 level 分组，值为 code 集合）。

    只收能在原话里回指到锚点的节点；active 且非 orphan/冲突阻塞。
    """
    out: dict[str, set[str]] = {}
    norm = normalize(text)
    if not norm:
        return out
    for node in tree.active_nodes():
        hit = False
        for token in [node.name, *node.aliases]:
            ntok = normalize(token)
            if ntok and ntok in norm:
                span = find_span(text, token)
                if span is not None:
                    hit = True
                    break
        if hit:
            out.setdefault(node.level.value, set()).add(node.code)
    return out


def check_consistency(
    text: str, code: str, tree: SpaceTree
) -> tuple[bool, list[str]]:
    """比对候选路径与原话命中节点，返回 ``(一致, 不一致明细)``。

    逐级（campus→room）检查：原话在该级命中的节点集合若非空，且候选路径该级节点
    不在其中，即为不一致；明细写清哪一级、原话写什么、候选路径是什么。
    """
    if code not in tree.nodes:
        return False, ["候选码不在树中"]
    path = tree.path(code)
    path_by_level: dict[str, str] = {n.level.value: n.code for n in path}
    mentioned = mention_nodes(text, tree)
    mismatches: list[str] = []
    for level in (s.value for s in SpaceLevel):
        codes = mentioned.get(level)
        if not codes:
            continue
        candidate_code = path_by_level.get(level, "")
        if candidate_code and candidate_code not in codes:
            got = "、".join(
                tree.nodes[c].name for c in sorted(codes) if c in tree.nodes
            )
            want = tree.nodes[candidate_code].name if candidate_code in tree.nodes else candidate_code
            mismatches.append(
                f"{level} 级不一致：原话写「{got}」，候选 {code} 的该级为「{want}」"
            )
    return (len(mismatches) == 0), mismatches
