"""可解释路径一致性打分（判定引擎 8/17）。

分量：楼栋 + 楼层 + 科室 + 房间 + 别名 + 同层兄弟惩罚，各自权重从配置读。
每项分量连同命中依据一起输出；分数量纲固定 0~1；同权重同输入逐字段可复现。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import ScoreDetail, SpaceTree
from .analyze import Term
from .locate import normalize
from .recall import Candidate

# 默认权重（可配置入口见 SCORING_WEIGHTS，调用方可覆写）。
DEFAULT_WEIGHTS: dict[str, float] = {
    "building": 0.20,
    "floor": 0.20,
    "department": 0.25,
    "room": 0.15,
    "alias": 0.20,
    "sibling_penalty": -0.10,
}
SCORING_WEIGHTS = dict(DEFAULT_WEIGHTS)

MAX_CANDIDATES = 20


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 4)


def score_candidate(
    candidate: Candidate,
    tree: SpaceTree,
    terms: list[Term],
    siblings: set[str],
    weights: dict[str, float] | None = None,
) -> tuple[float, list[ScoreDetail]]:
    """给单个候选打分，返回总分与逐项明细。"""
    w = weights or SCORING_WEIGHTS
    node = candidate.node
    # 候选路径上各级别的标准名与别名
    path = tree.path(node.code) if node.code in tree.nodes else [node]
    by_type: dict[str, list[str]] = {}
    for pn in path:
        t = pn.level.value
        by_type.setdefault(t, []).append(pn.name)
        by_type[t].extend(pn.aliases)
        if t == "campus":
            by_type.setdefault("building", []).append(pn.name)

    details: list[ScoreDetail] = []
    total = 0.0
    for dimension in ("building", "floor", "department", "room"):
        hits = [t.text for t in terms if t.type == dimension]
        pool = by_type.get(dimension, [])
        matched = any(
            normalize(h) and any(normalize(h) in normalize(p) or normalize(p) in normalize(h)
                                 for p in pool)
            for h in hits
        )
        value = 1.0 if matched else 0.0
        weight = w.get(dimension, 0.0)
        total += weight * value
        details.append(ScoreDetail(
            dimension=dimension, weight=weight, value=value,
            basis=f"原话分量 {'/'.join(hits) or '（无）'} vs 路径 {'/'.join(pool) or '（无）'}",
        ))

    alias_hit = 1.0 if candidate.channel in {"alias", "name_prefix"} else 0.0
    total += w.get("alias", 0.0) * alias_hit
    details.append(ScoreDetail(
        dimension="alias", weight=w.get("alias", 0.0), value=alias_hit,
        basis=f"命中通道 {candidate.channel}",
    ))

    penalized = 1.0 if node.code in siblings else 0.0
    total += w.get("sibling_penalty", 0.0) * penalized
    details.append(ScoreDetail(
        dimension="sibling_penalty", weight=w.get("sibling_penalty", 0.0),
        value=penalized, basis="该码在同层兄弟干扰集中" if penalized else "非兄弟干扰项",
    ))
    return _clamp01(total), details


def rank_candidates(
    candidates: list[Candidate],
    tree: SpaceTree,
    terms: list[Term],
    sibling_codes: set[str],
    weights: dict[str, float] | None = None,
) -> list[tuple[Candidate, float, list[ScoreDetail]]]:
    """按分数降序排序（同分按 code 字典序），保证可复现。"""
    scored = []
    for cand in candidates:
        score, details = score_candidate(cand, tree, terms, sibling_codes, weights)
        scored.append((cand, score, details))
    scored.sort(key=lambda x: (-x[1], x[0].code))
    return scored
