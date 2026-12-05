"""三栏对照（T37）：人工基线 / 规则基线 / 融合指派，同跑金标准逐例归因。

另跑中文概念归一化对照集只作机制泛化参照，标 not_a_product_metric=true，
不进 README 准确率表述。
"""

from __future__ import annotations

from pathlib import Path

from ..models import SpaceTree
from . import metrics
from .gold import load_gold, rule_baseline_predict, to_gold_view, fusion_predict


def _pairs(gold_dir, predict, tree) -> list[tuple[dict, dict]]:
    pairs = []
    for row in load_gold(gold_dir):
        pred = predict(row["input"]["text"], tree)
        pairs.append((to_gold_view(row), pred))
    return pairs


def human_baseline_predict(text: str, tree: SpaceTree) -> dict:
    """人工基线 predictor：直接给金标准期望（人工标注的期望判定 + 耗时经验值）。

    这是对照的「人工作业正确率参照」栏，耗时 1–3 分钟/条为经验推断值。
    """
    for row in load_gold("tests/gold"):
        if row["input"]["text"] == text:
            return {"verdict": row["expected_verdict"],
                    "code": row.get("expected_code", ""),
                    "manual_minutes_per_item": 1.5}
    return {"verdict": "unprocessed", "code": ""}


def compare(gold_dir: str | Path, tree: SpaceTree) -> dict:
    """产出三栏对照 + 逐例差异归因。"""
    gold_dir = Path(gold_dir)
    gold_rows = load_gold(gold_dir)
    columns = {
        "human_baseline": human_baseline_predict,
        "rule_baseline": rule_baseline_predict,
        "fusion": fusion_predict,
    }
    result: dict = {"columns": {}, "per_case": []}
    for name, predict in columns.items():
        pairs = _pairs(gold_dir, predict, tree)
        c = metrics.compute_confusion(pairs)
        result["columns"][name] = {
            **metrics.all_metrics(c),
            "counts": {"tp": c.tp, "fp": c.fp, "fn": c.fn, "tn": c.tn},
        }
    # 逐例差异归因：规则基线 vs 融合，差异落在哪条规则。
    rule_preds = [rule_baseline_predict(r["input"]["text"], tree) for r in gold_rows]
    fuse_preds = [fusion_predict(r["input"]["text"], tree) for r in gold_rows]
    for row, rp, fp in zip(gold_rows, rule_preds, fuse_preds):
        if rp["verdict"] == fp["verdict"] and rp.get("code") == fp.get("code"):
            continue
        attribution = (
            "R1 路径一致性：规则基线未校验楼栋/科室全链，融合指派检出矛盾并拒答（T22）"
            if fp.get("suspect") else
            "别名/召回通道差异：融合指派改变了候选判定"
        )
        result["per_case"].append({
            "case_id": row["case_id"], "text": row["input"]["text"],
            "rule": rp, "fusion": fp, "attribution": attribution,
        })
    # 中文概念归一化对照集：只作机制泛化，不作准确率依据。
    result["concept_probe"] = {
        "not_a_product_metric": True,
        "note": "中文概念归一化对照集只作机制泛化参照，不参与通过判定与 README 准确率表述",
        "samples": [
            {"text": "普外二区", "standard": "普外二病区"},
            {"text": "营养食堂", "standard": "营养科"},
            {"text": "老住院部", "standard": "住院部"},
        ],
    }
    return result
