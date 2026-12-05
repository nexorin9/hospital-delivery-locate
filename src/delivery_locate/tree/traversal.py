"""路径全链遍历与一致性校验（判定引擎 5/17）。

源产品证据 code_trie.py 的 get_all_parents / get_all_children，改写为空间树的
父链 / 子孙链 / 全链三组查询；并实现「沿逆序祖先逐层抽取派送须知」的 guidelines。
"""

from __future__ import annotations

from ..models import SpaceLevel, SpaceNode, SpaceTree


def ancestors(tree: SpaceTree, code: str) -> list[SpaceNode]:
    """自根到父（不含自身）的祖先链。"""
    return list(reversed(tree.ancestors(code)))


def descendants(tree: SpaceTree, code: str) -> list[SpaceNode]:
    return tree.descendants(code)


def full_path(tree: SpaceTree, code: str) -> list[SpaceNode]:
    """campus → … → room 的完整路径（含自身）。"""
    if code not in tree.nodes:
        return []
    return tree.path(code)


def path_codes(tree: SpaceTree, code: str) -> list[str]:
    return [n.code for n in full_path(tree, code)]


def levels_on_path(tree: SpaceTree, code: str) -> list[SpaceLevel]:
    return [n.level for n in full_path(tree, code)]


def collect_guidelines(tree: SpaceTree, code: str) -> list[str]:
    """沿逆序祖先逐层抽取派送须知/禁送区/接收时段，随指派带出。"""
    out: list[str] = []
    for node in reversed(full_path(tree, code)):
        for item in node.guidelines:
            if item and item not in out:
                out.append(item)
    return out


def path_matches_components(
    tree: SpaceTree, code: str, components: dict[str, list[str]]
) -> tuple[bool, list[str]]:
    """把候选节点的全链与抽取出的楼栋/楼层/科室分量逐级比对。

    ``components`` 形如 ``{"building": ["外科楼"], "floor": ["3层"], ...}``。
    返回 ``(是否一致, 不一致明细)``；对不上的级别写清「哪一级对不上」。
    """
    if code not in tree.nodes:
        return False, ["候选码不在树中"]
    path = full_path(tree, code)
    by_level: dict[str, list[str]] = {}
    for node in path:
        by_level.setdefault(node.level.value, []).append(node.name)
        by_level[node.level.value].extend(node.aliases)
    mismatches: list[str] = []
    for level, tokens in components.items():
        if level not in {s.value for s in SpaceLevel}:
            continue
        if not tokens:
            continue
        haystack = " ".join(by_level.get(level, []))
        hit = any(tok and tok in haystack for tok in tokens)
        if not hit:
            mismatches.append(
                f"{level} 级不一致：原话写「{'/'.join(tokens)}」，候选路径为 "
                f"{'、'.join(by_level.get(level, [])) or '（无）'}"
            )
    return (len(mismatches) == 0), mismatches
