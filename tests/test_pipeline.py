"""T30 端点级编排：金标准四指标达标 + 版本绑定 + 错误隔离 + 订单汇总。"""

from __future__ import annotations

import json
from pathlib import Path

from delivery_locate.engine.pipeline import run_batch
from delivery_locate.eval.gold import DEFAULT_TREE, evaluate, fusion_predict
from delivery_locate.tree.loader import load_space_tree_csv

PROJECT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT / "tests" / "samples"


def test_金标准四指标达标():
    tree = load_space_tree_csv(DEFAULT_TREE)
    result = evaluate(PROJECT / "tests" / "gold", fusion_predict, tree)
    assert result["precision"] >= 0.90
    assert result["recall"] >= 0.85
    assert result["ambiguity_reject_rate"] >= 0.90
    assert result["unprocessed_rate"] <= 0.10
    assert result["meets_thresholds"] is True
    out = PROJECT / "reports" / "gold-matrix.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def test_端点级tree_version绑定():
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_pipeline")
    assert result.tree_version == "SPT-2026-11-01"
    for a in result.assignments:
        assert a.tree_version == result.tree_version
        if a.state.value == "assigned":
            assert a.code and a.quote_span and a.tree_version


def test_每单两端点():
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_pipeline")
    assert len(result.assignments) == len(result.orders) * 2


def test_错误隔离单端点异常不中断整批():
    # 空描述端点标 unprocessed，其余正常指派，批次数不受影响。
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_pipeline")
    unproc = [a for a in result.assignments if a.state.value == "unprocessed"]
    assigned = [a for a in result.assignments if a.state.value == "assigned"]
    assert unproc and assigned
