#!/usr/bin/env python3
"""合成空间树 + 配送单生成器（T13 / T35），固定 seed 逐字节可复现。

院内真实配送/空间资产数据不可发布，故另建可重跑的取数路：合成带同层同名节点对
的压力树与脏订单表。**只进 tests/fixtures 与 tests/stress，不参与通过判定**。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import random
from pathlib import Path

SEED = 20261119
VERSION = "SYN-2026-11-01"

BUILDINGS = ["外科楼", "内科楼", "住院部", "门诊楼", "医技楼", "康复楼"]
DEPTS = ["普外一病区", "普外二病区", "普外三病区", "骨科病区", "康复医学科",
         "儿科门诊", "儿科病区", "营养科", "心内科", "呼吸科"]
RARE = ["䶮", "龘", "靐", "齉"]  # GB18030 扩展区生僻字


def gen_space_tree(n_buildings: int = 6, n_rooms: int = 500) -> list[dict]:
    rng = random.Random(SEED)
    rows = [{
        "code": "CAMPUS-MAIN", "name": "主院区", "parent_code": "", "level": "campus",
        "aliases": "本部", "status": "active", "tree_version": VERSION,
    }]
    for b in range(n_buildings):
        bname = BUILDINGS[b % len(BUILDINGS)]
        bcode = f"BLD-{b}"
        rows.append({"code": bcode, "name": bname, "parent_code": "CAMPUS-MAIN",
                     "level": "building", "aliases": "", "status": "active", "tree_version": VERSION})
        for f in range(1, 6):
            fcode = f"FLR-{b}-{f}"
            rows.append({"code": fcode, "name": f"{bname}{f}层", "parent_code": bcode,
                         "level": "floor", "aliases": f"{bname}{f}楼",
                         "status": "active", "tree_version": VERSION})
            for d in range(3):
                dcode = f"DEPT-{b}-{f}-{d}"
                dname = DEPTS[(b + f + d) % len(DEPTS)]
                rows.append({"code": dcode, "name": dname, "parent_code": fcode,
                             "level": "department", "aliases": "", "status": "active",
                             "tree_version": VERSION})
    # 房间补足到 n_rooms；刻意造 20 对同层同名（跨楼层同号房）。
    for r in range(n_rooms):
        b = r % n_buildings
        f = 1 + (r // n_buildings) % 5
        parent = f"DEPT-{b}-{f}-{r % 3}"
        room_no = 200 + r % 120
        # 每 25 间造一次同层同名冲突（同 parent 同名）。
        name = "305房" if r % 25 == 0 else f"{room_no}房"
        rows.append({"code": f"ROOM-{r}", "name": name, "parent_code": parent,
                     "level": "room", "aliases": str(room_no), "status": "active",
                     "tree_version": VERSION})
    return rows


def gen_orders(n: int = 2000) -> list[list[str]]:
    rng = random.Random(SEED)
    header = ["订单号", "起点描述", "终点描述", "餐次", "订餐科室", "送达时限", "备注"]
    rows = [header]
    for i in range(n):
        b = BUILDINGS[i % len(BUILDINGS)]
        floor = 1 + i % 5
        dept = DEPTS[i % len(DEPTS)]
        start = f"{b}{floor}层"
        end = dept
        remark = ""
        if i % 17 == 0:
            end = f"{dept}{200 + i % 120}房"
        if i % 23 == 0:
            end = f"{dept}{RARE[i % len(RARE)]}科"  # 生僻字脏数据
        if i % 29 == 0:
            end = ""  # 空描述
        if i % 31 == 0:
            end = f"{dept}与{DEPTS[(i+1) % len(DEPTS)]}"  # 一格多地址
        if i % 37 == 0:
            remark = "标本快到了"  # 时间模糊
        rows.append([f"SYN-{i:06d}", start, end, "早餐" if i % 2 else "午餐",
                     dept, "11:30", remark])
    return rows


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tests/stress", help="输出目录")
    ap.add_argument("--mode", choices=["base", "stress"], default="stress",
                    help="base=2000 行 / stress=3000 行 + 500 节点")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    random.seed(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    n_orders = 3000 if args.mode == "stress" else 2000
    n_rooms = 500 if args.mode == "stress" else 300
    tree = gen_space_tree(n_rooms=n_rooms)
    orders = gen_orders(n_orders)

    tree_path = out / "space_tree.csv"
    with tree_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "name", "parent_code", "level",
                                           "aliases", "status", "tree_version"])
        w.writeheader()
        w.writerows(tree)
    orders_path = out / "配送单导出表.csv"
    with orders_path.open("w", encoding="gb18030", newline="") as fh:
        csv.writer(fh).writerows(orders)

    print(f"mode={args.mode} seed={args.seed}")
    print(f"space_tree: {len(tree)} nodes -> {tree_path} sha256={sha256_file(tree_path)[:16]}")
    print(f"orders: {len(orders)-1} rows -> {orders_path} sha256={sha256_file(orders_path)[:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
