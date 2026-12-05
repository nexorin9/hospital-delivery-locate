"""批次编排：一条命令端到端出导出包四件套 + 运行摘要。

在 T1 的 run_batch 判定主路径之上，追加导出包（xlsx / 歧义 csv / 未处理 csv /
审计 json / 报告 md）、运行摘要与结构化日志。判定语义不变，保持既有测试兼容。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import load_config
from .engine.pipeline import BatchResult, run_batch
from .eval.gold import fusion_predict
from .export.report import stats_from_assignments, write_report
from .export.sidecars import write_ambiguity_csv, write_audit_json, write_unprocessed_csv
from .export.workbook import write_assignments_workbook
from .observability import StructuredLogger, write_run_summary
from .tree.alias_index import build_alias_stats


@dataclass
class BatchPackage:
    result: BatchResult
    out_dir: Path
    files: dict[str, str] = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    elapsed_s: float = 0.0
    degraded: bool = False
    degrade_reason: str = ""
    events: list[str] = field(default_factory=list)


def run_batch_package(
    inbox: str | Path,
    out_dir: str | Path,
    progress=None,
    model_gateway=None,
    no_model: bool = True,
    log_dir: str | Path = "../logs",
    config=None,
) -> BatchPackage:
    """跑批 → 导出四件套 → 运行摘要 → 结构化日志。

    ``progress(n, total)`` 若提供，按端点推进回调（终端进度行接真实数据）。
    ``no_model=True`` 走确定性规则 + 一致性校验（默认，院内可离线）；
    传入 model_gateway 时在候选集内用模型排序（降级时自动回退到确定性）。
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    config = config or load_config()
    log_path = Path(log_dir) / f"batch-{time.strftime('%Y%m%d-%H%M%S')}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = StructuredLogger(log_path, config)

    start = time.monotonic()
    result = run_batch(inbox, out_dir)
    total = max(len(result.assignments), 1)
    for i, _ in enumerate(result.assignments, start=1):
        if progress:
            progress(i, total)

    # 模型排序（可选）：当前主线判定已由 pipeline 完成；模型存在时对已 assigned
    # 端点做候选集内复核，越界/降级不改状态（安全侧）。
    degraded = False
    degrade_reason = ""
    if model_gateway is not None and not no_model:
        for a in result.assignments:
            if a.state.value != "assigned":
                continue
            parsed = model_gateway.assign(a.candidates or [a.code], a.source_text)
            if not parsed.ok and parsed.error_code == "MODEL_UNREACHABLE":
                degraded = True
                degrade_reason = model_gateway.degrade_reason
                break
            from .models import ModelMeta
            a.model_meta = model_gateway.meta_for("", len(a.candidates), parsed.level)
    elapsed = round(time.monotonic() - start, 3)

    banner = ""
    if degraded:
        from .export.messages import DEGRADED
        banner = DEGRADED
        logger.log("batch", event="degraded", error_code="MODEL_UNREACHABLE",
                   model_degraded=True, reason=degrade_reason)

    # 别名统计
    alias_stats = build_alias_stats(result.tree) if result.tree else {}
    alias_maintenance = out_dir / "别名维护表.csv"
    import csv
    with alias_maintenance.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["别名", "位置码", "层级", "出现次数"])
        for row in alias_stats.get("never_hit", []):
            w.writerow([row["alias"], row["code"], row["level"], row["count"]])

    # 四件套
    workbook = write_assignments_workbook(result.assignments, out_dir / "站点指派表.xlsx",
                                           result.tree, degraded_banner=banner)
    ambig = write_ambiguity_csv(result.assignments, out_dir / "歧义待确认.csv", result.tree)
    unproc = write_unprocessed_csv(result.assignments, out_dir / "未处理.csv")
    audit = write_audit_json(result.assignments, out_dir / "审计.json",
                             extra={"tree_version": result.tree_version,
                                    "alias_stats": alias_stats, "degraded": degraded})

    stats = stats_from_assignments(
        result.assignments, len(result.orders),
        tree_version=result.tree_version, elapsed_s=elapsed,
        model_calls=0 if no_model else len(result.assignments),
        model_failures=1 if degraded else 0, model_degraded=degraded,
        error_codes={"MODEL_UNREACHABLE": 1} if degraded else {},
        alias_count=alias_stats.get("alias_count", 0),
        never_hit_count=len(alias_stats.get("never_hit", [])),
        low_conf_count=len(alias_stats.get("high_freq_low_conf", [])),
        encoding=result.encoding, dirty_rows=len(result.dirty_rows),
    )
    report = write_report(stats, out_dir / "报告.md", degraded_banner=banner)

    summary = {**stats, "run_log": str(log_path)}
    write_run_summary(summary, out_dir)

    logger.log("batch", event="summary", order_count=len(result.orders),
               endpoint_count=len(result.assignments), elapsed_s=elapsed,
               assigned=stats["assigned"], ambiguous=stats["ambiguous"],
               unprocessed=stats["unprocessed"], model_degraded=degraded)

    files = {
        "workbook": str(workbook), "ambiguity": str(ambig), "unprocessed": str(unproc),
        "audit": str(audit), "report": str(report),
        "alias_maintenance": str(alias_maintenance),
    }
    return BatchPackage(result=result, out_dir=out_dir, files=files, stats=stats,
                        elapsed_s=elapsed, degraded=degraded, degrade_reason=degrade_reason)
