#!/usr/bin/env python3
"""性能与规模基准（T36）：60 / 300 / 3000 单三档跑批，打印耗时与峰值内存。"""

from __future__ import annotations

import argparse
import csv
import resource
import tempfile
import time
from pathlib import Path

from delivery_locate.engine.pipeline import run_batch

VERSION = "BENCH-1"


def _make_inbox(n: int, root: Path) -> Path:
    inbox = root / f"inbox_{n}"
    inbox.mkdir(parents=True, exist_ok=True)
    rows = [{"code": "CAMPUS-MAIN", "name": "主院区", "parent_code": "", "level": "campus",
             "aliases": "本部", "status": "active", "tree_version": VERSION},
            {"code": "BLD-1", "name": "外科楼", "parent_code": "CAMPUS-MAIN", "level": "building",
             "aliases": "", "status": "active", "tree_version": VERSION},
            {"code": "DEPT-1", "name": "普外二病区", "parent_code": "BLD-1", "level": "department",
             "aliases": "普外二区", "status": "active", "tree_version": VERSION}]
    with (inbox / "space_tree.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "name", "parent_code", "level",
                                           "aliases", "status", "tree_version"])
        w.writeheader(); w.writerows(rows)
    with (inbox / "orders.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["订单号", "起点描述", "终点描述", "餐次", "订餐科室", "送达时限", "备注"])
        for i in range(n):
            w.writerow([f"B-{i:06d}", "外科楼", "普外二病区", "早餐", "普外二病区", "11:30", ""])
    return inbox


def bench_one(n: int) -> dict:
    with tempfile.TemporaryDirectory() as td:
        inbox = _make_inbox(n, Path(td))
        out = Path(td) / "out"
        start = time.monotonic()
        result = run_batch(inbox, out)
        elapsed = time.monotonic() - start
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS ru_maxrss 单位为字节，Linux 为 KB。
        import platform
        peak_mb = peak / (1024 * 1024) if platform.system() == "Darwin" else peak / 1024
        return {
            "orders": n, "endpoints": len(result.assignments),
            "elapsed_s": round(elapsed, 3),
            "per_order_ms": round(elapsed / n * 1000, 3) if n else 0,
            "peak_mem_mb": round(peak_mb, 1),
        }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="60,300,3000")
    args = ap.parse_args()
    for n in (int(x) for x in args.sizes.split(",")):
        stat = bench_one(n)
        print(f"{stat['orders']} 单 / {stat['endpoints']} 端点："
              f"{stat['elapsed_s']}s（单均 {stat['per_order_ms']}ms）"
              f" 峰值内存 {stat['peak_mem_mb']}MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
