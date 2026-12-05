"""T14 建树：五层链 / 孤儿 / 跨院区同码 / 父码乱序 / 环状引用。"""

from __future__ import annotations

from delivery_locate.models import SpaceLevel, SpaceNode
from delivery_locate.tree.builder import build_tree, candidates_from_tree


def _n(code, name, parent, level, version="V1"):
    return SpaceNode(code=code, name=name, parent_code=parent,
                     level=SpaceLevel(level), tree_version=version)


def test_五层链完整():
    nodes = [
        _n("C", "主院区", "", "campus"), _n("B", "外科楼", "C", "building"),
        _n("F", "外科楼3层", "B", "floor"), _n("D", "普外二病区", "F", "department"),
        _n("R", "312房", "D", "room"),
    ]
    tree = build_tree(nodes)
    assert [n.code for n in tree.path("R")] == ["C", "B", "F", "D", "R"]
    assert tree.nodes["R"].campus_code == "C"


def test_父码乱序不影响建树():
    nodes = [_n("R", "312房", "D", "room"), _n("D", "普外二病区", "F", "department"),
             _n("F", "外科楼3层", "B", "floor"), _n("B", "外科楼", "C", "building"),
             _n("C", "主院区", "", "campus")]
    tree = build_tree(nodes)
    assert tree.children("D") == [] or "R" in tree.children_index["D"]
    assert [n.code for n in tree.path("R")] == ["C", "B", "F", "D", "R"]


def test_孤儿节点标记且不进候选():
    nodes = [_n("C", "主院区", "", "campus"), _n("X", "孤儿房", "MISSING", "room")]
    tree = build_tree(nodes)
    assert tree.nodes["X"].orphan is True
    assert "X" not in [n.code for n in candidates_from_tree(tree)]
    assert any("孤儿" in e for e in tree.build_errors)


def test_跨院区同号房间保持独立键():
    nodes = [
        _n("C1", "主院区", "", "campus"), _n("C2", "东院区", "", "campus"),
        _n("R1", "305房", "C1", "room"), _n("R2", "305房", "C2", "room"),
    ]
    tree = build_tree(nodes)
    assert "R1" in tree.nodes and "R2" in tree.nodes
    assert tree.nodes["R1"].campus_code == "C1"
    assert tree.nodes["R2"].campus_code == "C2"
    assert len(tree.nodes) == 4


def test_环状引用记build_errors不死循环():
    nodes = [_n("A", "甲", "B", "building"), _n("B", "乙", "A", "building")]
    tree = build_tree(nodes)
    assert any("成环" in e for e in tree.build_errors)


def test_decommissioned不进候选():
    nodes = [_n("C", "主院区", "", "campus"), _n("X", "废置房", "C", "room")]
    nodes[1].status = "decommissioned"
    tree = build_tree(nodes)
    assert "X" not in [n.code for n in candidates_from_tree(tree)]
