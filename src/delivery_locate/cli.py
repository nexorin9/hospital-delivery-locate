"""命令行入口：``python -m delivery_locate batch|commit|report|eval``。

交付形态 = 批处理 CLI + 导出包。batch 一条命令端到端出四件套 + 运行摘要；
commit 是写回闸门（降级态拒绝、未确认行跳过）；report 复看批次；eval 复算金标准四指标。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .batch import run_batch_package
from .config import load_config
from .console import progress_line
from .engine.pipeline import run_batch
from .ingest.orders_file import OrderReadError
from .tree.loader import SpaceTreeError

_STATE_LABEL = {
    "assigned": "已指派", "ambiguous": "歧义待确认", "unprocessed": "未处理",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="delivery_locate",
        description="院内配送地点指派系统：把配送单地址原话指派为院内唯一在册位置码",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    batch = sub.add_parser("batch", help="跑一个批次：读单 → 判定 → 出导出包四件套")
    batch.add_argument("--inbox", required=True, help="投递目录（配送单 + 空间资产台账）")
    batch.add_argument("--out", required=True, help="产物目录")
    batch.add_argument("--space-source", choices=["file", "api", "sql"], default="file",
                       help="空间资产取数路（默认 file；api/sql 需配环境变量）")
    batch.add_argument("--shift", default="AM", help="班次（AM/PM）")
    batch.add_argument("--no-model", action="store_true", help="不调模型，走确定性规则 + 一致性校验")

    commit = sub.add_parser("commit", help="只提交已确认行 → 写回配送调度系统")
    commit.add_argument("--out", required=True, help="批次产物目录")
    commit.add_argument("--ledger", default=".state/writeback_ledger.sqlite", help="幂等台账路径")
    commit.add_argument("--allow-degraded", action="store_true",
                        help="显式允许降级态提交（默认拒绝）")

    report = sub.add_parser("report", help="复看某批概况（不跑批、不写回）")
    report.add_argument("--out", required=True, help="批次产物目录")
    report.add_argument("--json", action="store_true", help="机器可读输出")

    evalp = sub.add_parser("eval", help="在金标准上复算四指标")
    evalp.add_argument("--gold", default="tests/gold", help="金标准目录")
    evalp.add_argument("--pred", default="", help="预测产物（可选）")
    evalp.add_argument("--out", default="reports/gold-matrix.json", help="指标输出路径")
    return parser


def _cmd_batch(args: argparse.Namespace) -> int:
    """batch：一条命令出四件套 + 运行摘要；退出码语义 0 成功 / 非 0 失败。"""
    try:
        def progress(n: int, total: int):
            # 进度行用回车覆写同一行（状态刷新，无缓动无插值）；终态再清掉。
            if sys.stdout.isatty():
                sys.stdout.write("\r" + progress_line(n, total))
                sys.stdout.flush()
        pkg = run_batch_package(args.inbox, args.out, progress=progress,
                                no_model=getattr(args, "no_model", True))
    except (FileNotFoundError, OrderReadError, SpaceTreeError, PermissionError) as exc:
        print(f"跑批失败：{exc}", file=sys.stderr)
        return 2
    if sys.stdout.isatty():
        sys.stdout.write("\r" + " " * 60 + "\r")  # 清掉进度行，终态只留摘要

    counts = pkg.result.count_by_state()
    print(f"批次 · 台账版本 {pkg.result.tree_version or '（台账未标版本）'}")
    print(
        f"读取配送单 {len(pkg.result.orders)} 单"
        f"（脏行 {len(pkg.result.dirty_rows)} 条已记未处理）"
        f"　编码 {pkg.result.encoding or '（xlsx，无编码概念）'}"
    )
    # 保持竖切验收断言：「端点判定 16 个」
    print(
        "端点判定 {total} 个：{assigned} · {ambiguous} · {unprocessed}".format(
            total=len(pkg.result.assignments),
            assigned=_STATE_LABEL["assigned"] + " " + str(counts["assigned"]),
            ambiguous=_STATE_LABEL["ambiguous"] + " " + str(counts["ambiguous"]),
            unprocessed=_STATE_LABEL["unprocessed"] + " " + str(counts["unprocessed"]),
        )
    )
    if pkg.degraded:
        print(f"降级提示：{pkg.degrade_reason}；本批禁止提交")
    for item in pkg.result.assignments:
        if item.state.value == "assigned":
            q = item.quote_span.text if item.quote_span else ""
            print(f"  已指派 {item.order_no} {item.endpoint} → {item.code}　命中原话「{q}」")
        elif item.state.value == "ambiguous":
            print(f"  待确认 {item.order_no} {item.endpoint}　{item.reason}")
    print("导出包：")
    for label in ("workbook", "ambiguity", "unprocessed", "audit", "report"):
        print(f"  {label}: {pkg.files[label]}")
    return 0


def _cmd_commit(args: argparse.Namespace) -> int:
    from .writeback.states import assert_commit_allowed, filter_confirmable
    from .writeback.client import RoutesClient, build_route_body
    from .writeback.ledger import Ledger

    out = Path(args.out)
    audit_path = out / "审计.json"
    if not audit_path.exists():
        print(f"commit 失败：找不到审计 json：{audit_path}", file=sys.stderr)
        return 2
    data = json.loads(audit_path.read_text(encoding="utf-8"))
    records = data.get("assignments", [])
    degraded = bool(data.get("degraded", False))
    config = load_config()
    if degraded and not args.allow_degraded:
        try:
            assert_commit_allowed(False)
        except PermissionError as exc:
            print(f"commit 拒绝执行：{exc}", file=sys.stderr)
            return 3

    ledger = Ledger(args.ledger)
    client = RoutesClient(config, ledger)
    # 按订单配对起终点；只提交已确认行。
    by_order: dict[str, dict] = {}
    for rec in records:
        by_order.setdefault(rec["order_no"], {})[rec["endpoint"]] = rec
    confirmed_rows, skipped = filter_confirmable([
        {**r, "state": r.get("state", "assigned")}
        for rec in records for r in [rec]
    ])
    written = reused = pending = 0
    for order_no, endpoints in by_order.items():
        start = endpoints.get("start")
        end = endpoints.get("end")
        if not start or not end:
            continue
        if not (start.get("confirmed") and start.get("confirmed_by")
                and start.get("confirmed_at")):
            skipped.append({"order_no": order_no, "skip_reason": "CONFIRM_MISSING"})
            continue
        body = build_route_body(start, end, order_no, start.get("tree_version", ""),
                                start.get("confirmed_by", ""), start.get("confirmed_at", ""))
        result = client.write(body)
        if result.action == "written_back":
            written += 1
        elif result.action == "reused":
            reused += 1
        elif result.action == "pending_writeback":
            pending += 1
    print(json.dumps({
        "written_back": written, "idempotent_reused": reused,
        "pending_writeback": pending, "skipped_unconfirmed": len(skipped),
        "requests_sent": client.request_count, "ledger_count": ledger.count(),
    }, ensure_ascii=False))
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    out = Path(args.out)
    summary_path = out / "run-summary.json"
    if not summary_path.exists():
        print(f"report 失败：找不到运行摘要：{summary_path}", file=sys.stderr)
        return 2
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"批次报告 · 台账版本 {data.get('tree_version', '')}")
        print(f"  读取 {data.get('order_count', 0)} 单 · 端点 {data.get('endpoint_count', 0)} 条")
        print(f"  已指派 {data.get('assigned', 0)} · 歧义 {data.get('ambiguous', 0)}"
              f" · 未处理 {data.get('unprocessed', 0)}")
        print(f"  耗时 {data.get('elapsed_s', 0)} 秒 · 降级 {data.get('model_degraded', False)}")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    from .eval.gold import fusion_predict, evaluate
    try:
        result = evaluate(args.gold, fusion_predict)
    except FileNotFoundError as exc:
        print(f"eval 失败：{exc}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in
                      ("precision", "recall", "ambiguity_reject_rate", "unprocessed_rate",
                       "meets_thresholds")}, ensure_ascii=False))
    return 0 if result["meets_thresholds"] else 4


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return {
        "batch": _cmd_batch, "commit": _cmd_commit,
        "report": _cmd_report, "eval": _cmd_eval,
    }[args.command](args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
