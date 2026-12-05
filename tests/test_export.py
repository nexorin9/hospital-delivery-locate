"""T38-T40 导出包：14列xlsx / 三件sidecar / 报告 md / 契约测试。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from openpyxl import load_workbook

from delivery_locate.batch import run_batch_package
from delivery_locate.engine.pipeline import run_batch
from delivery_locate.export.report import render_report, stats_from_assignments
from delivery_locate.export.sidecars import (
    audit_field_completeness, audit_records, quote_span_verification, write_audit_json,
)
from delivery_locate.export.workbook import COLUMNS, write_assignments_workbook

PROJECT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT / "tests" / "samples"


def test_xlsx_14列冻结对齐():
    result = run_batch(SAMPLES, "/tmp/exp_xlsx")
    p = write_assignments_workbook(result.assignments, "/tmp/exp_xlsx/站点指派表.xlsx", result.tree)
    wb = load_workbook(p)
    ws = wb.worksheets[0]
    assert len(COLUMNS) == 14
    assert [c.value for c in ws[1]][:len(COLUMNS)] == COLUMNS
    assert ws.freeze_panes == "A2"
    # 命中原话列固定宽度
    qcol = COLUMNS.index("命中原话") + 1
    letter = ws.cell(row=1, column=qcol).column_letter
    assert ws.column_dimensions[letter].width > 0


def test_分页行数守恒():
    from delivery_locate.export.workbook import assignment_rows, write_workbook
    result = run_batch(SAMPLES, "/tmp/exp_page")
    rows = assignment_rows(result.assignments, result.tree)
    p = write_workbook(rows, "/tmp/exp_page/p.xlsx")
    wb = load_workbook(p)
    total = sum(ws.max_row - 1 for ws in wb.worksheets)
    assert total == len(rows)


def test_审计字段齐全与回指100():
    result = run_batch(SAMPLES, "/tmp/exp_audit")
    records = audit_records(result.assignments)
    assert audit_field_completeness(records) == 1.0
    assert quote_span_verification(records) == 1.0
    p = write_audit_json(result.assignments, "/tmp/exp_audit/审计.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["field_completeness"] == 1.0


def test_报告md数字():
    result = run_batch(SAMPLES, "/tmp/exp_report")
    stats = stats_from_assignments(result.assignments, len(result.orders))
    md = render_report(stats)
    assert "批次概况" in md and str(len(result.orders)) in md
    assert "下一步" in md


def test_降级横幅出现在报告与xlsx():
    result = run_batch(SAMPLES, "/tmp/exp_deg")
    from delivery_locate.export.workbook import write_assignments_workbook
    p = write_assignments_workbook(result.assignments, "/tmp/exp_deg/b.xlsx", result.tree,
                                    degraded_banner="模型不可达")
    wb = load_workbook(p)
    assert "降级" in str(wb.worksheets[0]["A1"].value)
    md = render_report({}, degraded_banner="模型不可达")
    assert "降级提示" in md


def test_导出包契约四件套齐全(tmp_path):
    pkg = run_batch_package(SAMPLES, tmp_path / "out", no_model=True,
                            log_dir=str(tmp_path / "logs"))
    out = pkg.out_dir
    assert (out / "站点指派表.xlsx").exists()
    assert (out / "歧义待确认.csv").exists()
    assert (out / "未处理.csv").exists()
    assert (out / "审计.json").exists()
    assert (out / "报告.md").exists()
    # xlsx 订单行数 = 输入单数
    wb = load_workbook(out / "站点指派表.xlsx")
    assert sum(ws.max_row - 1 for ws in wb.worksheets) == len(pkg.result.orders)
    # 报告数字与 csv 行数一致
    summary = json.loads((out / "run-summary.json").read_text(encoding="utf-8"))
    with (out / "歧义待确认.csv").open(encoding="utf-8-sig") as fh:
        amb = sum(1 for _ in csv.reader(fh)) - 1
    with (out / "未处理.csv").open(encoding="utf-8-sig") as fh:
        unp = sum(1 for _ in csv.reader(fh)) - 1
    assert summary["ambiguous"] == amb
    assert summary["unprocessed"] == unp
