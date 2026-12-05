#!/usr/bin/env python3
"""生成真实形态的配送单导出表样例（脱敏）。

产物两份，内容相同、形态不同：

- ``tests/samples/配送单导出表_早班.xlsx``：xlsx 导出表，含**合并单元格**
  （同一订单写两行）、**一格多地址**、**空终点描述**、**缺订单号的脏行**，
  表头列序与常见模板不同（送达时限在最后），用来验证「列名从表头读」；
- ``tests/samples/配送单导出表_早班.csv``：同一批数据的 **GB18030** 编码版本，
  含扩展区生僻字（编码 4 字节），GBK 解不开、只有 GB18030 能往返。

重跑：``python scripts/make_sample_orders.py``（幂等，覆盖既有文件）。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests" / "samples"

#: 表头列序刻意不同于常见模板 —— 读取必须按列名，不能按列序。
HEADER = ["订单号", "起点描述", "终点描述", "订餐科室", "餐次", "备注", "送达时限"]

#: 生僻字「䶮」在 GB18030 扩展区（4 字节），GBK 解不开。
RARE_CHAR = "䶮"

ROWS: list[list[str]] = [
    [
        "YC-20261119-0001",
        "营养科",
        "外科楼 3 层 普外二病区 312 房",
        "普外二病区",
        "午餐",
        "请送到 312 房，禁送区勿入",
        "11:30",
    ],
    ["YC-20261119-0002", "外科楼 3 层", "普外二病区", "普外二病区", "午餐", "", "11:30"],
    [
        "YC-20261119-0003",
        "营养科",
        "儿科",
        "营养科",
        "午餐",
        "门诊还是住院待确认",
        "11:30",
    ],
    ["YC-20261119-0004", "营养科", "", "营养科", "晚餐", "终点待补", "17:30"],
    [
        "YC-20261119-0005",
        "外科楼 3 层 普外二病区 312 房",
        "外科楼 3 层 普外二病区 315 房",
        "普外二病区",
        "晚餐",
        "一格里三个地址：外科楼3层普外二病区312房、外科楼3层普外二病区315房、内科楼1层",
        "17:30",
    ],
    ["", "外科楼 3 层", "普外二病区", "普外二病区", "晚餐", "缺订单号的脏行", "17:30"],
    [
        "YC-20261119-0007",
        "外科楼 3 层",
        "东院区1号楼 3 层",
        "营养科",
        "午餐",
        f"家属 {RARE_CHAR}先生 代取",
        "11:30",
    ],
    [
        "YC-20261119-0008",
        "营养科",
        "外科楼 3 层 普外二病区",
        "骨科病区",
        "午餐",
        "分两行写的一单",
        "12:00",
    ],
    [
        "YC-20261119-0008",
        "",
        "",
        "普外二病区",
        "晚餐",
        "第二行补的备注",
        "12:00",
    ],
    [
        "YC-20261119-0010",
        "康复医学科",
        "305 房",
        "康复医学科",
        "午餐",
        "跨院区同名房间",
        "11:30",
    ],
]


def build_xlsx(path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "配送单"

    sheet.append(HEADER)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9E2F3")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in ROWS:
        sheet.append(row)

    widths = [20, 28, 32, 14, 8, 40, 12]
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + idx)].width = width
    sheet.freeze_panes = "A2"

    # 同一订单写两行：订单号单元格纵向合并（第 9、10 行）。
    sheet.merge_cells("A9:A10")

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def build_csv(path: Path) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(HEADER)
    for row in ROWS:
        writer.writerow(row)
    # GB18030：扩展区生僻字 4 字节，GBK 解不开。
    path.write_bytes(buffer.getvalue().encode("gb18030"))


def main() -> None:
    build_xlsx(SAMPLES / "配送单导出表_早班.xlsx")
    build_csv(SAMPLES / "配送单导出表_早班.csv")
    print(f"已生成 {SAMPLES / '配送单导出表_早班.xlsx'}")
    print(f"已生成 {SAMPLES / '配送单导出表_早班.csv'}（GB18030）")


if __name__ == "__main__":
    main()
