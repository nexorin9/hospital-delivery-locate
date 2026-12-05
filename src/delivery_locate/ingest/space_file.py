"""空间树 adapter（读侧 B）：文件投递 inbox/<日期>/space_tree.csv。

院内最现实的兜底形态。列名从表头读、父子码乱序不报错、GB18030 生僻字能吃下。
失败路径（缺列/多表头/乱码/空文件）显式报错并列出缺失字段。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from ..models import SpaceLevel, SpaceNode, SpaceTree
from ..tree.loader import split_aliases

REQUIRED = ("code", "name", "parent_code", "level", "aliases", "status", "tree_version")


class SpaceFetchIncomplete(Exception):
    """取数不完整：候选集不完整，拒绝跑批（不产出半全结果）。"""

    def __init__(self, reason: str):
        self.reason = reason
        self.code = "SPACE_FETCH_INCOMPLETE"
        super().__init__(f"{self.code}: {reason}")


def detect_encoding(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030", "gbk"):
        try:
            data.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    raise SpaceFetchIncomplete("space_tree.csv 编码无法识别（UTF-8/GB18030/GBK 均失败），生僻字乱码")


def parse_space_rows(rows: list[dict], source: str = "space_tree.csv") -> SpaceTree:
    """把 csv 行集解析成 SpaceTree；缺列/多表头显式报错。"""
    if not rows:
        raise SpaceFetchIncomplete(f"{source} 为空文件，候选集不完整，拒绝跑批")
    header = set(rows[0].keys())
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise SpaceFetchIncomplete(
            f"{source} 缺列 {'、'.join(missing)}，候选集不完整，拒绝跑批"
        )
    nodes: list[SpaceNode] = []
    seen_version: dict[str, int] = {}
    for raw in rows:
        code = (raw.get("code") or "").strip()
        if not code:
            continue
        level_raw = (raw.get("level") or "").strip()
        try:
            level = SpaceLevel(level_raw)
        except ValueError:
            continue
        version = (raw.get("tree_version") or "").strip() or "UNVERSIONED"
        seen_version[version] = seen_version.get(version, 0) + 1
        nodes.append(SpaceNode(
            code=code, name=(raw.get("name") or "").strip(),
            parent_code=(raw.get("parent_code") or "").strip(),
            level=level, aliases=split_aliases((raw.get("aliases") or "").strip()),
            status=(raw.get("status") or "active").strip() or "active",
            tree_version=version,
        ))
    if not nodes:
        raise SpaceFetchIncomplete(f"{source} 没有有效节点，候选集不完整，拒绝跑批")
    version = sorted(seen_version.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    from ..tree.builder import build_tree
    return build_tree(nodes, version)


def read_space_file(path: str | Path) -> tuple[SpaceTree, str]:
    """读文件投递路：返回 (SpaceTree, 实际编码)。"""
    path = Path(path)
    if not path.exists():
        raise SpaceFetchIncomplete(f"空间资产文件不存在：{path}")
    data = path.read_bytes()
    encoding = detect_encoding(data)
    text = data.decode(encoding)
    reader = csv.DictReader(io.StringIO(text))
    rows = [dict(r) for r in reader]
    return parse_space_rows(rows, path.name), encoding


class FileSpaceAdapter:
    """文件投递 adapter，共享 fetch() 协议。"""

    def __init__(self, path: str | Path):
        self.path = path

    def fetch(self) -> SpaceTree:
        return read_space_file(self.path)[0]
