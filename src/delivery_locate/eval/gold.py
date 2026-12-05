"""金标准加载与逐例对齐；规则基线 predictor。

只从 tests/gold/ 读标注（绝不读 tests/stress/），按 case_id 对齐预测，输出逐例
交集列。规则基线 = 精确匹配 + 别名查 + 房间号正则（不调模型），供 T30 融合指派对照。
"""

from __future__ import annotations

import json
from pathlib import Path

from ..engine.locate import normalize
from ..engine.recall import recall_full
from ..models import SpaceTree
from ..tree.loader import load_space_tree_csv
from . import metrics

DEFAULT_TREE = Path(__file__).resolve().parents[3] / "tests" / "samples" / "space_tree.csv"


def load_gold(gold_dir: str | Path) -> list[dict]:
    """加载 tests/gold/gold_cases.jsonl；强制只认这个文件名。"""
    gold_dir = Path(gold_dir)
    path = gold_dir / "gold_cases.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"金标准文件不存在：{path}")
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def to_gold_view(row: dict) -> dict:
    return {
        "case_id": row["case_id"],
        "verdict": row["expected_verdict"],
        "code": row.get("expected_code", ""),
        "basis": row.get("expected_basis", ""),
    }


def rule_baseline_predict(text: str, tree: SpaceTree) -> dict:
    """规则基线：确定性召回 → 最深层 → 唯一即命中 / 多解即拒答 / 零命中即未处理。

    不做路径一致性校验（那是融合指派补上的能力），因此楼栋与楼层矛盾的单会被
    规则基线误指——这正是 benchmark 要暴露的差距。
    """
    if not text or not text.strip():
        return {"verdict": "unprocessed", "code": "", "reason": "描述为空"}
    result = recall_full(text, tree)
    if not result.candidates:
        return {"verdict": "unprocessed", "code": "", "reason": "零命中"}
    deepest = max(c.depth for c in result.candidates)
    top = [c for c in result.candidates if c.depth == deepest]
    if len(top) > 1:
        return {"verdict": "ambiguous", "code": "", "reason": "同层多解"}
    return {"verdict": "assigned", "code": top[0].code, "reason": "唯一命中"}


def evaluate(
    gold_dir: str | Path,
    predict,
    tree: SpaceTree | None = None,
) -> dict:
    """跑一轮评测：predict(text, tree) → {verdict, code}。返回指标 + 逐例列。"""
    tree = tree or load_space_tree_csv(DEFAULT_TREE)
    rows = load_gold(gold_dir)
    pairs: list[tuple[dict, dict]] = []
    for row in rows:
        gold_view = to_gold_view(row)
        pred = predict(row["input"]["text"], tree)
        pairs.append((gold_view, pred))
    confusion = metrics.compute_confusion(pairs)
    result = metrics.all_metrics(confusion)
    result.update({
        "counts": {
            "tp": confusion.tp, "fp": confusion.fp, "fn": confusion.fn, "tn": confusion.tn,
            "total": confusion.total, "should_reject": confusion.should_reject,
            "rejected": confusion.rejected, "unprocessed": confusion.unprocessed,
        },
        "per_case": confusion.per_case,
        "thresholds": metrics.THRESHOLDS,
        "meets_thresholds": metrics.meets_thresholds(result),
        "tree_version": tree.version,
    })
    return result


def fusion_predict(text: str, tree: SpaceTree, use_model=None) -> dict:
    """融合指派：确定性召回 + 路径一致性校验（模型可选）。

    与规则基线的唯一差别：唯一命中后追加路径一致性校验，矛盾用例标 suspect
    并按「交人工=拒答」计为 ambiguous。这是 T30 融合指派达标的关键。
    """
    from ..engine.consistency import check_consistency
    base = rule_baseline_predict(text, tree)
    if base["verdict"] != "assigned":
        return base
    ok, mismatches = check_consistency(text, base["code"], tree)
    if not ok:
        return {"verdict": "ambiguous", "code": "", "reason": "路径不一致存疑交人工：" + "；".join(mismatches),
                "suspect": True, "inconsistencies": mismatches}
    return base
