"""空间树构建（判定引擎 1/17 · 2/17）。

权威实体绑定：跨系统只认 ``code``，永不按 name 写回；同名不同码靠 parent_code
全链消歧。本模块负责：父子索引、level 序、跨院区同码保留为不同键、孤儿标记、
decommissioned 过滤、同层同名冲突检测与 ambiguous_source 子树降级。
"""

from __future__ import annotations

from collections import defaultdict

from ..models import LEVEL_ORDER, SpaceLevel, SpaceNode, SpaceTree
from .loader import split_aliases  # 复用别名拆分口径，避免两份逻辑漂移


def build_tree(nodes: list[SpaceNode], version: str = "") -> SpaceTree:
    """由 SpaceNode 列表建树；父码乱序不影响结果。"""
    tree = SpaceTree(version=version)
    for node in nodes:
        tree.nodes[node.code] = node
    _build_index(tree)
    tree.version = version or _detect_version(tree)
    _resolve_campus(tree)
    _mark_orphans(tree)
    _mark_cycles(tree)
    detect_conflicts(tree)
    return tree


def _build_index(tree: SpaceTree) -> None:
    idx: dict[str, list[str]] = defaultdict(list)
    for code, node in tree.nodes.items():
        if node.parent_code:
            idx[node.parent_code].append(code)
    for key in idx:
        idx[key].sort()
    tree.children_index = dict(idx)


def _detect_version(tree: SpaceTree) -> str:
    counts: dict[str, int] = defaultdict(int)
    for node in tree.nodes.values():
        if node.tree_version:
            counts[node.tree_version] += 1
    if not counts:
        return ""
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _resolve_campus(tree: SpaceTree) -> None:
    """沿父链向上找 campus code，写入 node.campus_code。"""
    for code, node in tree.nodes.items():
        seen = {code}
        current = code
        campus = ""
        while current:
            cur = tree.nodes.get(current)
            if cur is None:
                break
            if cur.level == SpaceLevel.CAMPUS:
                campus = cur.code
                break
            current = cur.parent_code
            if current in seen:
                break
            seen.add(current)
        node.campus_code = campus or (
            code if node.level == SpaceLevel.CAMPUS else node.parent_code
        )


def _mark_orphans(tree: SpaceTree) -> None:
    for code, node in tree.nodes.items():
        if node.parent_code and node.parent_code not in tree.nodes:
            node.orphan = True
            tree.build_errors.append(
                f"位置码 {code} 的父码 {node.parent_code} 不在台账中，判为孤儿节点"
            )


def _mark_cycles(tree: SpaceTree) -> None:
    for code in tree.nodes:
        seen: set[str] = set()
        current = code
        while current:
            if current in seen:
                tree.build_errors.append(f"位置码 {code} 的父子关系成环，涉及 {current}")
                break
            seen.add(current)
            node = tree.nodes.get(current)
            if node is None:
                break
            current = node.parent_code


def detect_conflicts(tree: SpaceTree) -> None:
    """规则 R8：同一 (parent_code, name) 命中 ≥2 个 active 节点 → 冲突子树降级。"""
    groups: dict[tuple[str, str], list[SpaceNode]] = defaultdict(list)
    for node in tree.nodes.values():
        if node.status == "active":
            groups[(node.parent_code, node.name)].append(node)
    for (parent, name), members in groups.items():
        if len(members) < 2:
            continue
        codes = sorted(m.code for m in members)
        detail = f"台账同层同名冲突（parent={parent or '根'}, name={name}）：{'、'.join(codes)}"
        tree.conflicts.append(detail)
        tree.build_errors.append(f"TREE_AMBIGUOUS_SOURCE: {detail}")
        for member in members:
            member.blocked_by_conflict = True
            member.conflict_reason = detail
            # 冲突节点的所有子孙一并标 blocked（降级传播）。
            stack = list(tree.children_index.get(member.code, []))
            seen = {member.code}
            while stack:
                child = stack.pop(0)
                if child in seen or child not in tree.nodes:
                    continue
                seen.add(child)
                cn = tree.nodes[child]
                cn.blocked_by_conflict = True
                cn.conflict_reason = detail
                stack.extend(tree.children_index.get(child, []))


def enrich_tree(tree: SpaceTree) -> SpaceTree:
    """对已建好的树补充校园码、冲突标记（不重建索引），供旧加载器复用。"""
    _resolve_campus(tree)
    _mark_orphans(tree)
    detect_conflicts(tree)
    return tree


def candidates_from_tree(tree: SpaceTree) -> list[SpaceNode]:
    """进入候选集的节点：active + 非孤儿 + 未被同层同名冲突阻塞。"""
    return [n for n in tree.nodes.values()
            if n.status == "active" and not n.orphan and not n.blocked_by_conflict]
