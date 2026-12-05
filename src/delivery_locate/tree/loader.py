"""空间资产台账 → 空间树（竖切阶段的最小解析内核）。

这里只做一件事：把台账的每一行变成 ``SpaceNode``，并把父子关系索引起来。
正式的「文件投递 adapter」（编码探测、缺列报错、脏行计数、只读断言）由后续
取数适配任务落到 ``ingest/space_file.py``；本模块是它复用的解析内核。

台账里常见的脏数据在这里就显式记下来，不静默丢：
- 缺列 → 直接报错（缺哪列写清楚）；
- 层级取值不在五层之内 → 记 build_errors 并跳过该行；
- 父码在台账里不存在 → 孤儿节点，记 build_errors 且不进候选集；
- 父子互指成环 → 记 build_errors。
"""

from __future__ import annotations

import csv
from pathlib import Path

from ..models import SpaceLevel, SpaceNode, SpaceTree

#: 台账必须有的列（缺一列就没法建树）。
REQUIRED_COLUMNS = ("code", "name", "parent_code", "level", "aliases", "status", "tree_version")

#: 别名列的分隔符（院内导出表里三种都见过）。
_ALIAS_SEPARATORS = "|；;,"


class SpaceTreeError(Exception):
    """台账读不出来 / 缺列 / 无法建树。"""


def split_aliases(raw: str) -> list[str]:
    """把别名列拆成列表；分隔符各异的台账都能吃下。"""
    if not raw:
        return []
    out: list[str] = []
    buf: list[str] = []
    for ch in raw:
        if ch in _ALIAS_SEPARATORS:
            value = "".join(buf).strip()
            if value:
                out.append(value)
            buf = []
            continue
        buf.append(ch)
    value = "".join(buf).strip()
    if value:
        out.append(value)
    return out


def load_space_tree_csv(path: str | Path) -> SpaceTree:
    """读台账 csv 并建树。"""
    path = Path(path)
    raw = path.read_bytes()
    encoding = "utf-8-sig"
    for candidate in ("utf-8-sig", "gb18030", "gbk"):
        try:
            text = raw.decode(candidate)
            encoding = candidate
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - 三种编码都失败属极端情况
        raise SpaceTreeError(f"{path.name}：编码无法识别（UTF-8 / GB18030 / GBK 均失败）")

    reader = csv.DictReader(text.splitlines())
    header = reader.fieldnames or []
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise SpaceTreeError(
            f"{path.name}：台账缺列 {'、'.join(missing)}；"
            f"实际表头为 {'、'.join(header) if header else '（空）'}"
        )

    tree = SpaceTree()
    for raw_row in reader:
        code = (raw_row.get("code") or "").strip()
        name = (raw_row.get("name") or "").strip()
        if not code:
            tree.build_errors.append("台账存在空位置码的行，已跳过")
            continue
        level_raw = (raw_row.get("level") or "").strip()
        try:
            level = SpaceLevel(level_raw)
        except ValueError:
            tree.build_errors.append(
                f"位置码 {code} 的层级取值「{level_raw}」不在 "
                f"{'、'.join(l.value for l in SpaceLevel)} 之内，已跳过"
            )
            continue
        node = SpaceNode(
            code=code,
            name=name,
            parent_code=(raw_row.get("parent_code") or "").strip(),
            level=level,
            aliases=split_aliases((raw_row.get("aliases") or "").strip()),
            status=(raw_row.get("status") or "active").strip() or "active",
            tree_version=(raw_row.get("tree_version") or "").strip(),
        )
        if code in tree.nodes:
            tree.build_errors.append(f"位置码 {code} 在台账中重复，保留首次出现的一条")
            continue
        tree.nodes[code] = node

    _build_children_index(tree)
    tree.version = _detect_version(tree)
    _mark_orphans(tree)
    _mark_cycles(tree)
    return tree


def _build_children_index(tree: SpaceTree) -> None:
    for code, node in tree.nodes.items():
        if not node.parent_code:
            continue
        tree.children_index.setdefault(node.parent_code, []).append(code)
    for key in tree.children_index:
        tree.children_index[key] = sorted(tree.children_index[key])


def _detect_version(tree: SpaceTree) -> str:
    """台账版本 = 出现最多的 tree_version。"""
    counts: dict[str, int] = {}
    for node in tree.nodes.values():
        if node.tree_version:
            counts[node.tree_version] = counts.get(node.tree_version, 0) + 1
    if not counts:
        return ""
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _mark_orphans(tree: SpaceTree) -> None:
    for code, node in tree.nodes.items():
        if node.parent_code and node.parent_code not in tree.nodes:
            tree.build_errors.append(
                f"位置码 {code} 的父码 {node.parent_code} 不在台账中，判为孤儿节点"
            )


def _mark_cycles(tree: SpaceTree) -> None:
    """检测父子环：沿父链回溯时遇到重复节点即成环。"""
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
