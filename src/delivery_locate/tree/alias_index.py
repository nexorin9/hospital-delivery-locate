"""别名倒排索引 + 版本化 + 命中统计（判定引擎 3/17 · 4/17）。

别名是院内地址与台账标准名之间的桥。别名表随 tree_version 版本化，一个别名指向
多个码时不覆盖（存列表）。命中统计分本批 / 跨批次累计两档，产出从未命中清单与
高频低置信别名，交物业空间管理岗维护。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ..models import SpaceTree
from ..engine.locate import normalize
from .builder import candidates_from_tree


@dataclass
class AliasEntry:
    """一条别名索引条目。"""

    alias: str
    codes: list[str] = field(default_factory=list)
    tree_version: str = ""
    hit_batch: int = 0
    hit_total: int = 0


class AliasIndex:
    """别名 → 位置码列表的倒排索引，按版本隔离。"""

    def __init__(self, tree_version: str = ""):
        self.tree_version = tree_version
        self.by_alias: dict[str, AliasEntry] = {}

    def build(self, tree: SpaceTree) -> "AliasIndex":
        """从当前树建索引（只收 active 节点）。别名归一后入索引；一个别名多码存列表。"""
        self.tree_version = tree.version
        self.by_alias = {}
        for node in candidates_from_tree(tree):
            for token in [node.name, *node.aliases]:
                key = normalize(token)
                if not key:
                    continue
                entry = self.by_alias.setdefault(
                    key, AliasEntry(alias=key, tree_version=tree.version)
                )
                if node.code not in entry.codes:
                    entry.codes.append(node.code)
        return self

    def lookup(self, text: str) -> list[tuple[str, str]]:
        """返回 ``(别名归一值, 位置码)`` 列表；命中即累计本批次数。"""
        norm = normalize(text)
        out: list[tuple[str, str]] = []
        for key, entry in self.by_alias.items():
            if key and key in norm:
                entry.hit_batch += 1
                for code in entry.codes:
                    out.append((key, code))
        return out

    def commit_batch(self) -> None:
        """把本批命中次数并入跨批次累计，并清零本批。"""
        for entry in self.by_alias.values():
            entry.hit_total += entry.hit_batch
            entry.hit_batch = 0

    def never_hit(self, tree: SpaceTree) -> list[dict]:
        """从未命中别名清单：别名、标准码、层级、出现次数（按次数降序，稳定可复现）。"""
        # 「出现次数」= 该别名在台账里被登记的码数（维护岗据此决定删/留）。
        rows: list[dict] = []
        for entry in self.by_alias.values():
            if entry.hit_total > 0:
                continue
            for code in entry.codes:
                node = tree.nodes.get(code)
                rows.append({
                    "alias": entry.alias,
                    "code": code,
                    "level": node.level.value if node else "",
                    "count": len(entry.codes),
                })
        rows.sort(key=lambda r: (-r["count"], r["alias"], r["code"]))
        return rows

    def high_freq_low_conf(self, tree: SpaceTree) -> list[dict]:
        """高频但低置信别名：命中多却指向 ≥2 个码（常导致歧义），优先维护。"""
        rows = []
        for entry in self.by_alias.values():
            if entry.hit_total >= 2 and len(entry.codes) >= 2:
                rows.append({
                    "alias": entry.alias,
                    "codes": list(entry.codes),
                    "hit_total": entry.hit_total,
                })
        rows.sort(key=lambda r: (-r["hit_total"], r["alias"]))
        return rows


def build_alias_stats(tree: SpaceTree) -> dict:
    """一步到位产出别名统计（供导出包使用）。"""
    index = AliasIndex(tree.version).build(tree)
    return {
        "version": index.tree_version,
        "never_hit": index.never_hit(tree),
        "high_freq_low_conf": index.high_freq_low_conf(tree),
        "alias_count": len(index.by_alias),
    }
