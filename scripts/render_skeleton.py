#!/usr/bin/env python3
"""把视觉骨架渲染出来看：终端四子命令版式 + 导出 xlsx 样例。

这一层是**灰度骨架**，只渲染假数据、不接业务逻辑 —— 用来确认版式、状态区分
与导出表格的样式是否符合 ``docs/DESIGN.md``。后续任务把真数据接进同一套
样式与版式。

用法：

```bash
python3 scripts/render_skeleton.py --out out/skeleton
```

产物：

* 终端：四个子命令的运行摘要 + 进度行 + 单行一单 + 空态 / 错态 / 降级态；
* 表格：``skeleton.xlsx``（满数据）、``empty.xlsx``（空态）、``error.xlsx``（错态）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from delivery_locate import console  # noqa: E402
from delivery_locate.export import messages, skeleton  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="渲染视觉骨架（灰度，假数据）")
    parser.add_argument("--out", default="out/skeleton", help="表格产物目录（默认 out/skeleton）")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("── 终端 · 运行摘要（四个子命令）" + "─" * 32)
    for title, builder in (
        ("batch", console.batch_skeleton),
        ("commit", console.commit_skeleton),
        ("report", console.report_skeleton),
        ("eval", console.eval_skeleton),
    ):
        print(f"\n[{title}]")
        for line in builder():
            print(line)

    print("\n── 终端 · 进度行与单行一单" + "─" * 33)
    print(console.progress_line(37, 60))
    print(
        console.order_line(
            order_no="YC-20261119-0137",
            start_name="营养科",
            start_code="DEPT-NUTR",
            end_name="312房",
            end_code="ROOM-SURG-2-312",
            quote="312 房",
            state="assigned",
        )
    )

    print("\n── 终端 · 空态 / 错态 / 降级态" + "─" * 31)
    for line in console.empty_state():
        print(line)
    for line in console.error_state(messages.fetch_incomplete(), "SPACE_FETCH_INCOMPLETE"):
        print(line)
    print(console.degraded_banner())

    print("\n── 导出表格 · 样例" + "─" * 36)
    full = skeleton.render_skeleton_workbook(out_dir / "skeleton.xlsx")
    empty = skeleton.render_empty_workbook(out_dir / "empty.xlsx")
    error = skeleton.render_error_workbook(out_dir / "error.xlsx")
    for path in (full, empty, error):
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
