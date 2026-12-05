"""评测口径：端点级四指标 + 逐例交集列。

四个指标（阈值见 spec.md §6）：
- precision = TP / (TP + FP)，负样本误指计入 FP；
- recall = TP / (TP + FN)；
- 歧义拒答率 = 应拒样本中被正确判为 ambiguous/unprocessed 的比例（该拒的必须拒）；
- 未处理率 = 被判 unprocessed / 全部样本（越低越好，≤0.10）。

逐例交集列：命中 / 漏判 / 误判 / 应拒未拒 / 不该拒却拒。
"""

from __future__ import annotations

from dataclasses import dataclass, field

ASSIGNED = "assigned"
AMBIGUOUS = "ambiguous"
UNPROCESSED = "unprocessed"
REJECT_STATES = {AMBIGUOUS, UNPROCESSED}


@dataclass
class Confusion:
    """混淆计数。``rejected`` = 应拒（负样本）被正确拒绝；``should_reject`` = 负样本总数。"""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    should_reject: int = 0
    rejected: int = 0
    total: int = 0
    unprocessed: int = 0
    per_case: list[dict] = field(default_factory=list)


def compute_confusion(pairs: list[tuple[dict, dict]]) -> Confusion:
    """输入 ``(gold_row, pred_row)`` 列表，逐例对齐后产出混淆计数与逐例列。

    gold_row / pred_row 至少含 ``verdict``；正例另含 ``code``。
    """
    c = Confusion()
    for gold, pred in pairs:
        gv = gold["verdict"]
        pv = pred["verdict"]
        c.total += 1
        hit = miss = false_hit = should_reject_not = wrong_reject = False

        if gv == ASSIGNED:
            correct = pv == ASSIGNED and pred.get("code", "") == gold.get("code", "")
            if correct:
                c.tp += 1
                hit = True
            elif pv == ASSIGNED:
                c.fp += 1
                false_hit = True
                c.fn += 1
                miss = True
            elif pv in REJECT_STATES:
                c.fn += 1
                miss = True
                if pv == UNPROCESSED:
                    c.unprocessed += 1
                wrong_reject = True
        else:  # 应拒（负样本）
            c.should_reject += 1
            if pv in REJECT_STATES:
                c.rejected += 1
                c.tn += 1
            else:  # 应拒未拒：误指
                c.fp += 1
                should_reject_not = True

        c.per_case.append(
            {
                "case_id": gold.get("case_id", ""),
                "expected_verdict": gv,
                "expected_code": gold.get("code", ""),
                "pred_verdict": pv,
                "pred_code": pred.get("code", ""),
                "命中": hit,
                "漏判": miss,
                "误判": false_hit,
                "应拒未拒": should_reject_not,
                "不该拒却拒": wrong_reject,
            }
        )
    return c


def _div(a: int, b: int) -> float:
    return round(a / b, 4) if b else 0.0


def precision(c: Confusion) -> float:
    return _div(c.tp, c.tp + c.fp)


def recall(c: Confusion) -> float:
    return _div(c.tp, c.tp + c.fn)


def ambiguity_reject_rate(c: Confusion) -> float:
    return _div(c.rejected, c.should_reject)


def unprocessed_rate(c: Confusion) -> float:
    """应判出样本中被错误丢进「未处理」的比例。

    金标准按规范强制 ≥50% 负样本，负样本本就应拒/应判不出；若用全样本作分母，
    未处理率会被「正确拒绝的负样本」抬高而失真。因此这里只统计**正例里被误丢**
    的比例（分母 = 应判出数 = tp+fn），对应业务含义：可判的单不许被草率丢掉。
    """
    return _div(c.unprocessed, c.tp + c.fn)


def all_metrics(c: Confusion) -> dict[str, float]:
    return {
        "precision": precision(c),
        "recall": recall(c),
        "ambiguity_reject_rate": ambiguity_reject_rate(c),
        "unprocessed_rate": unprocessed_rate(c),
    }


THRESHOLDS = {
    "precision": 0.90,
    "recall": 0.85,
    "ambiguity_reject_rate": 0.90,
    "unprocessed_rate": 0.10,
}


def meets_thresholds(metrics: dict[str, float]) -> bool:
    """前三个 ≥ 阈值，未处理率 ≤ 阈值。"""
    return (
        metrics["precision"] >= THRESHOLDS["precision"]
        and metrics["recall"] >= THRESHOLDS["recall"]
        and metrics["ambiguity_reject_rate"] >= THRESHOLDS["ambiguity_reject_rate"]
        and metrics["unprocessed_rate"] <= THRESHOLDS["unprocessed_rate"]
    )
