"""T5 评测口径自检：已知混淆矩阵四指标数值 + 规则基线落盘。"""

from __future__ import annotations

import json
from pathlib import Path

from delivery_locate.eval import metrics
from delivery_locate.eval.gold import DEFAULT_TREE, evaluate, rule_baseline_predict
from delivery_locate.tree.loader import load_space_tree_csv

PROJECT = Path(__file__).resolve().parents[1]


def _pairs_from(spec: list[tuple[str, str, str, str]]):
    # (gold_verdict, gold_code, pred_verdict, pred_code)
    out = []
    for i, (gv, gc, pv, pc) in enumerate(spec):
        out.append((
            {"case_id": f"C{i}", "verdict": gv, "code": gc},
            {"verdict": pv, "code": pc},
        ))
    return out


def test_已知混淆矩阵四指标():
    spec = [
        ("assigned", "A1", "assigned", "A1"),  # TP
        ("assigned", "A2", "assigned", "A2"),  # TP
        ("assigned", "A3", "unprocessed", ""),  # FN + unprocessed
        ("assigned", "A4", "ambiguous", ""),   # FN
        ("assigned", "A5", "assigned", "WRONG"),  # FP + FN
        ("ambiguous", "", "ambiguous", ""),    # 拒
        ("ambiguous", "", "assigned", "A1"),   # 应拒未拒 → FP
        ("unprocessed", "", "unprocessed", ""),# 拒
    ]
    c = metrics.compute_confusion(_pairs_from(spec))
    assert c.tp == 2
    assert c.fp == 2          # A5 误指 + 负例应拒未拒
    assert c.fn == 3          # A3/A4/A5
    assert metrics.precision(c) == round(2 / 4, 4)
    assert metrics.recall(c) == round(2 / 5, 4)
    assert metrics.ambiguity_reject_rate(c) == round(2 / 3, 4)  # 3 个应拒(2 amb+1 unp)，拒了 2
    assert metrics.unprocessed_rate(c) == round(1 / 5, 4)  # 5 正例里 1 个被误丢未处理


def test_阈值判定():
    assert metrics.meets_thresholds({
        "precision": 0.92, "recall": 0.88,
        "ambiguity_reject_rate": 0.95, "unprocessed_rate": 0.05,
    }) is True
    assert metrics.meets_thresholds({
        "precision": 0.80, "recall": 0.88,
        "ambiguity_reject_rate": 0.95, "unprocessed_rate": 0.05,
    }) is False


def test_规则基线落盘四个数():
    tree = load_space_tree_csv(DEFAULT_TREE)
    result = evaluate(PROJECT / "tests" / "gold", rule_baseline_predict, tree)
    for key in ("precision", "recall", "ambiguity_reject_rate", "unprocessed_rate"):
        assert key in result and 0.0 <= result[key] <= 1.0
    out = PROJECT / "reports" / "gold-matrix.baseline.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    assert out.exists()
    print("baseline metrics:", {k: result[k] for k in metrics.THRESHOLDS})
