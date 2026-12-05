"""T15 同层同名冲突 → ambiguous_source 子树降级。"""

from __future__ import annotations

from delivery_locate.engine.pipeline import locate_endpoint
from delivery_locate.models import AssignState, DeliveryOrder, SpaceLevel, SpaceNode
from delivery_locate.tree.builder import build_tree


def _n(code, name, parent, level):
    return SpaceNode(code=code, name=name, parent_code=parent,
                     level=SpaceLevel(level), tree_version="V1")


def test_真冲突被标blocked():
    nodes = [
        _n("C", "主院区", "", "campus"), _n("B", "外科楼", "C", "building"),
        _n("F1", "儿科", "B", "department"), _n("F2", "儿科", "B", "department"),
    ]
    tree = build_tree(nodes)
    assert tree.nodes["F1"].blocked_by_conflict
    assert tree.nodes["F2"].blocked_by_conflict
    assert any("TREE_AMBIGUOUS_SOURCE" in e for e in tree.build_errors)


def test_名字相似但父不同不是真冲突():
    nodes = [
        _n("C", "主院区", "", "campus"), _n("B1", "外科楼", "C", "building"),
        _n("B2", "内科楼", "C", "building"),
        _n("D1", "儿科", "B1", "department"), _n("D2", "儿科", "B2", "department"),
    ]
    tree = build_tree(nodes)
    assert not tree.nodes["D1"].blocked_by_conflict
    assert not tree.nodes["D2"].blocked_by_conflict


def test_冲突子树指派全为ambiguous():
    nodes = [
        _n("C", "主院区", "", "campus"), _n("B", "外科楼", "C", "building"),
        _n("D1", "儿科", "B", "department"), _n("D2", "儿科", "B", "department"),
    ]
    tree = build_tree(nodes)
    order = DeliveryOrder(order_no="O1", end_text="儿科")
    a = locate_endpoint(order, "end", tree)
    assert a.state == AssignState.AMBIGUOUS  # 两个都被 blocked → 零命中候选 → 未指派


def test_冲突解除后恢复可指派():
    nodes = [
        _n("C", "主院区", "", "campus"), _n("B", "外科楼", "C", "building"),
        _n("D1", "儿科", "B", "department"), _n("D2", "儿科", "B", "department"),
    ]
    nodes[3].status = "decommissioned"
    tree = build_tree(nodes)
    assert not tree.nodes["D1"].blocked_by_conflict
    from delivery_locate.tree.builder import candidates_from_tree
    assert "D1" in [n.code for n in candidates_from_tree(tree)]
