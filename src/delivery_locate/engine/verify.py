"""三层校验（判定引擎 14/17）：结构 → 字典映射 → 业务一致性。

错了要能说清错在第几层；分层错误码 LAYER_STRUCTURE / LAYER_DICTIONARY /
LAYER_CONSISTENCY 便于报表按层归因。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import SpaceTree
from .consistency import check_consistency

LAYER_STRUCTURE = "LAYER_STRUCTURE"
LAYER_DICTIONARY = "LAYER_DICTIONARY"
LAYER_CONSISTENCY = "LAYER_CONSISTENCY"


@dataclass
class VerifyResult:
    ok: bool
    layer: str = ""
    reason: str = ""


def verify(code: str, tree: SpaceTree, candidates: list[str], text: str = "",
           tree_version: str = "") -> VerifyResult:
    """三层顺序校验；某层失败即返回该层错误码，不越层误报。"""
    # 第 1 层：结构校验
    node = tree.nodes.get(code)
    if node is None or not node.code or node.level is None or not node.tree_version:
        return VerifyResult(False, LAYER_STRUCTURE, "字段/类型校验失败：code 不存在或层级/版本缺失")
    if tree_version and node.tree_version != tree_version:
        return VerifyResult(False, LAYER_STRUCTURE,
                            f"tree_version 不符：候选为 {node.tree_version}，本批为 {tree_version}")
    # 第 2 层：字典映射（候选集命中）
    if code not in candidates:
        return VerifyResult(False, LAYER_DICTIONARY, f"位置码 {code} 不在本批候选集内")
    # 第 3 层：业务一致性（路径全链 + 原话分量）
    if text:
        ok, mismatches = check_consistency(text, code, tree)
        if not ok:
            return VerifyResult(False, LAYER_CONSISTENCY, "；".join(mismatches))
    return VerifyResult(True)
