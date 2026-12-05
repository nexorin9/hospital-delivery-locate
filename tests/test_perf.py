"""T36 性能护栏：3000行压力批时限 + 无内存持续增长 + 候选截断。"""

from __future__ import annotations

import sys
from pathlib import Path

from delivery_locate.engine.recall import CANDIDATE_LIMIT, recall_full
from delivery_locate.engine.pipeline import run_batch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))


def test_3000行压力批时限():
    from bench_batch import bench_one
    stat = bench_one(3000)
    assert stat["orders"] == 3000
    assert stat["elapsed_s"] < 10, f"3000 单耗时 {stat['elapsed_s']}s 超阈值"
    assert stat["peak_mem_mb"] < 500


def test_候选集超上限先截断():
    from delivery_locate.models import SpaceLevel, SpaceNode
    from delivery_locate.tree.builder import build_tree
    nodes = [SpaceNode(code="C", name="院区", level=SpaceLevel.CAMPUS, tree_version="V1")]
    for i in range(CANDIDATE_LIMIT + 10):
        nodes.append(SpaceNode(code=f"D{i}", name=f"同名", level=SpaceLevel.DEPARTMENT,
                               parent_code="C", tree_version="V1"))  # 会被冲突阻塞
    # 用不同名 + 同一别名制造多候选
    nodes = [SpaceNode(code="C", name="院区", level=SpaceLevel.CAMPUS, tree_version="V1")]
    for i in range(30):
        nodes.append(SpaceNode(code=f"D{i}", name=f"科{i}", aliases=["同名别名"],
                               level=SpaceLevel.DEPARTMENT, parent_code="C", tree_version="V1"))
    tree = build_tree(nodes, "V1")
    result = recall_full("同名别名", tree, limit=CANDIDATE_LIMIT)
    assert len(result.candidates) <= CANDIDATE_LIMIT
    assert result.truncated  # 有被截断的候选被记录
