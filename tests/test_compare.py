"""T37 三栏对照：三栏四指标齐备 + 逐例归因非空。"""

from __future__ import annotations

import json
from pathlib import Path

from delivery_locate.eval.compare import compare
from delivery_locate.eval.gold import DEFAULT_TREE
from delivery_locate.tree.loader import load_space_tree_csv

PROJECT = Path(__file__).resolve().parents[1]


def test_三栏四指标齐备():
    tree = load_space_tree_csv(DEFAULT_TREE)
    result = compare(PROJECT / "tests" / "gold", tree)
    assert set(result["columns"]) == {"human_baseline", "rule_baseline", "fusion"}
    for name, col in result["columns"].items():
        for metric in ("precision", "recall", "ambiguity_reject_rate", "unprocessed_rate"):
            assert metric in col, f"{name} 缺 {metric}"


def test_逐例归因非空():
    tree = load_space_tree_csv(DEFAULT_TREE)
    result = compare(PROJECT / "tests" / "gold", tree)
    assert result["per_case"]
    for item in result["per_case"]:
        assert item["attribution"].strip()
        assert item["case_id"]


def test_对照报告落盘():
    tree = load_space_tree_csv(DEFAULT_TREE)
    result = compare(PROJECT / "tests" / "gold", tree)
    assert result["concept_probe"]["not_a_product_metric"] is True
    out = PROJECT / "reports" / "gold-matrix.compare.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    assert json.loads(out.read_text(encoding="utf-8"))["columns"]["fusion"]["precision"] >= 0.90
