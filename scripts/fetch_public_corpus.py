#!/usr/bin/env python3
"""公开层级来源下载脚本（T13）+ 断网降级。

下载公开地址层级来源定义作为空间树替身来源（OpenAddresses sources，BSD-3-Clause；
许可逐 source 核对见脚本头）。内网离线时降级到内置种子语料，打印告警并标注
degraded_source=true，退出码 0。
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

# 许可：OpenAddresses 仓库 sources（https://github.com/openaddresses/openaddresses）
# 采用 BSD-3-Clause；本脚本只取「层级字段定义」作机制参照，不引入其数据到通过判定。
SOURCE_URL = "https://raw.githubusercontent.com/openaddresses/openaddresses/master/sources/cn/00.json"
SEED_ROWS = [
    {"code": "CAMPUS-SEED", "name": "种子院区", "parent_code": "", "level": "campus",
     "aliases": "种子本部", "status": "active", "tree_version": "SEED-1"},
    {"code": "BLD-SEED-1", "name": "种子1号楼", "parent_code": "CAMPUS-SEED", "level": "building",
     "aliases": "", "status": "active", "tree_version": "SEED-1"},
    {"code": "FLR-SEED-1-1", "name": "种子1号楼1层", "parent_code": "BLD-SEED-1", "level": "floor",
     "aliases": "", "status": "active", "tree_version": "SEED-1"},
]


def fetch(url: str, timeout: float = 3.0) -> str | None:
    """返回正文；网络不可达返回 None（不重试）。"""
    try:
        import httpx
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                return resp.text
    except Exception:
        return None
    return None


def write_seed(path: Path) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "name", "parent_code", "level",
                                           "aliases", "status", "tree_version"])
        w.writeheader()
        w.writerows(SEED_ROWS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="cache/public_corpus")
    ap.add_argument("--url", default=SOURCE_URL)
    ap.add_argument("--offline", action="store_true", help="强制走断网降级路径（测试用）")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "space_tree_seed.csv"
    if target.exists():
        print(f"已存在，复用：{target}")
        return 0
    body = None if args.offline else fetch(args.url)
    if body is None:
        write_seed(target)
        print("告警：网络不可达，已降级到内置种子语料；degraded_source=true")
        print(f"种子语料：{target}")
    else:
        # 公开来源只作机制参照，落原始 JSON 供审阅，不进通过判定。
        (out / "openaddresses_source.json").write_text(body, encoding="utf-8")
        write_seed(target)
        print(f"已下载公开来源定义（BSD-3-Clause）：{out / 'openaddresses_source.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
