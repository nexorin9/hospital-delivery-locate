"""导出包②（T39）：歧义待确认 csv、未处理 csv、审计 json。

审计 json 是规则 R5 与飞检语境的落点：每条指派留原话锚点、候选集版本、排除理由、
模型元数据、确认人、幂等键与回执号。字段齐全率必须 100%，quote_span 回指必须 100%。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ..engine.locate import verify_quote_span
from ..errors import reason_text
from ..models import Assignment, AssignState, SpaceTree

AUDIT_REQUIRED = [
    "order_no", "endpoint", "source_text", "code", "quote_span", "tree_version",
    "candidates", "excluded_siblings", "reason", "model_meta", "confirmed_by",
    "confirmed_at", "idempotency_key", "route_no", "state",
]


def _dump_csv(path: Path, header: list[str], rows: list[list]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def write_ambiguity_csv(assignments: list[Assignment], path: str | Path,
                        tree: SpaceTree | None = None) -> Path:
    """歧义待确认 csv：订单号 + 两端描述 + 候选集 + 被排除兄弟 + 排除理由。"""
    rows = []
    for a in assignments:
        if a.state != AssignState.AMBIGUOUS:
            continue
        rows.append([
            a.order_no,
            "、".join(a.candidates),
            "、".join(a.excluded_siblings),
            a.reason or "同层多解，交人工确认",
            a.source_text,
        ])
    return _dump_csv(Path(path),
                     ["订单号", "候选集", "被排除兄弟节点", "排除理由", "原话"],
                     rows)


def write_unprocessed_csv(assignments: list[Assignment], path: str | Path,
                          raw_row_no: int = 0) -> Path:
    """未处理 csv：订单号 + 描述 + 原因码 + 原因文案 + 文件行号。"""
    rows = []
    for a in assignments:
        if a.state != AssignState.UNPROCESSED:
            continue
        code = a.reason_code or "REASON_ZERO_HIT"
        rows.append([
            a.order_no, a.source_text, code, reason_text(code), raw_row_no, a.reason,
        ])
    return _dump_csv(Path(path),
                     ["订单号", "描述", "原因码", "原因文案", "文件行号", "判定说明"],
                     rows)


def audit_records(assignments: list[Assignment]) -> list[dict]:
    """每条 Assignment 的审计记录（字段齐全）。"""
    out = []
    for a in assignments:
        span = a.quote_span
        out.append({
            "order_no": a.order_no,
            "endpoint": a.endpoint,
            "source_text": a.source_text,
            "code": a.code,
            "quote_span": {"start": span.start, "end": span.end, "text": span.text} if span else None,
            "tree_version": a.tree_version,
            "candidates": list(a.candidates),
            "excluded_siblings": list(a.excluded_siblings),
            "exclusion_reasons": dict(a.exclusion_reasons),
            "reason": a.reason,
            "reason_code": a.reason_code,
            "state": a.state.value,
            "suspect": a.suspect,
            "inconsistencies": list(a.inconsistencies),
            "model_meta": a.model_meta.model_dump(),
            "confirmed": a.confirmed,
            "confirmed_by": a.confirmed_by,
            "confirmed_at": a.confirmed_at,
            "idempotency_key": a.idempotency_key,
            "route_no": a.route_no,
            "accepted_at": a.accepted_at,
        })
    return out


def audit_field_completeness(records: list[dict]) -> float:
    """审计字段齐全率：必填字段都 present（允许空值但键必须在）。"""
    if not records:
        return 0.0
    total = len(records) * len(AUDIT_REQUIRED)
    present = sum(1 for r in records for f in AUDIT_REQUIRED if f in r)
    return round(present / total, 4)


def quote_span_verification(records: list[dict]) -> float:
    """quote_span 回指校验通过率：每条非空 span 都能切出记录的子串。"""
    spans = [r for r in records if r.get("quote_span")]
    if not spans:
        return 1.0
    ok = 0
    from ..models import QuoteSpan
    for r in spans:
        s = r["quote_span"]
        span = QuoteSpan(start=s["start"], end=s["end"], text=s["text"])
        if verify_quote_span(r["source_text"], span):
            ok += 1
    return round(ok / len(spans), 4)


def write_audit_json(assignments: list[Assignment], path: str | Path,
                     extra: dict | None = None) -> Path:
    records = audit_records(assignments)
    payload = {
        "assignments": records,
        "field_completeness": audit_field_completeness(records),
        "quote_span_verification": quote_span_verification(records),
    }
    if extra:
        payload.update(extra)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
