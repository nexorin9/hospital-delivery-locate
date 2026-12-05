"""端到端竖切：真实形态配送单 → 一条带原话锚点的指派 → 落盘产物。

一条命令可复现：
``python -m delivery_locate batch --inbox tests/samples --out out/slice``
"""

from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

import pytest

from delivery_locate.engine.pipeline import run_batch
from delivery_locate.ingest.orders_file import read_orders_csv, read_orders_xlsx
from delivery_locate.models import AssignState

PROJECT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT / "tests" / "samples"
XLSX_SAMPLE = SAMPLES / "配送单导出表_早班.xlsx"
CSV_SAMPLE = SAMPLES / "配送单导出表_早班.csv"


def test_一条命令跑出可核对的指派表(tmp_path):
    result = run_batch(SAMPLES, tmp_path)
    out_file = tmp_path / "assignments.csv"
    assert out_file.exists()

    with out_file.open(encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    header, body = rows[0], rows[1:]
    assert header[0] == "订单号"
    assert len(body) == len(result.assignments) == 16

    assigned_rows = [r for r in body if r[header.index("状态")] == "assigned"]
    assert len(assigned_rows) == 13
    for row in assigned_rows:
        start = int(row[header.index("命中原话起")])
        end = int(row[header.index("命中原话止")])
        quote = row[header.index("命中原话")]
        source = row[header.index("原始描述")]
        assert source[start:end] == quote, "指派锚点必须能回指原话同一处"


def test_同名多解当场拒答():
    """"儿科"门诊住院各有一处 → 拒答，不猜。"""
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_slice")
    ambiguous = [a for a in result.assignments if a.state == AssignState.AMBIGUOUS]
    assert len(ambiguous) == 2
    paedi = [a for a in ambiguous if a.source_text == "儿科"]
    assert len(paedi) == 1
    assert set(paedi[0].candidates) == {"DEPT-PED-CLINIC", "DEPT-PED-WARD"}
    assert paedi[0].code == ""
    assert paedi[0].reason


def test_字段缺失不猜():
    """终点描述为空 → 未处理，不产出指派。"""
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_slice")
    unprocessed = [a for a in result.assignments if a.state == AssignState.UNPROCESSED]
    assert len(unprocessed) == 1
    assert unprocessed[0].endpoint == "end"
    assert unprocessed[0].code == ""


def test_脏行逐条留原因():
    result = run_batch(SAMPLES, PROJECT / "out" / "_test_slice")
    assert len(result.dirty_rows) == 1
    assert result.dirty_rows[0].reason == "订单号为空"
    assert result.dirty_rows[0].raw_row_no == 7


def test_xlsx与csv两路读出的配送单逐字段相等():
    """同一批数据两种形态（xlsx 合并单元格 / GB18030 csv）读出来必须一样。"""
    from_xlsx = read_orders_xlsx(XLSX_SAMPLE)
    from_csv = read_orders_csv(CSV_SAMPLE)

    assert from_csv.encoding == "gb18030"
    assert len(from_xlsx.orders) == len(from_csv.orders) == 8
    for left, right in zip(from_xlsx.orders, from_csv.orders):
        assert left.model_dump() == right.model_dump()


def test_生僻字在GB18030下往返一致():
    """扩展区生僻字只有 GB18030 能往返，GBK 解不开。"""
    result = read_orders_csv(CSV_SAMPLE)
    remarks = " ".join(o.remark for o in result.orders)
    assert "䶮" in remarks
    with pytest.raises(UnicodeDecodeError):
        CSV_SAMPLE.read_bytes().decode("gbk")


def test_合并单元格的两行并成一条单():
    result = read_orders_xlsx(XLSX_SAMPLE)
    merged = [o for o in result.orders if o.order_no == "YC-20261119-0008"]
    assert len(merged) == 1
    assert merged[0].start_text == "营养科"
    assert merged[0].end_text == "外科楼 3 层 普外二病区"
    assert "第二行补的备注" in merged[0].remark


def test_命令行一条命令可复现(tmp_path):
    """走真实入口（python -m delivery_locate），不是直接调函数。"""
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "delivery_locate",
            "batch",
            "--inbox",
            str(SAMPLES),
            "--out",
            str(tmp_path),
        ],
        cwd=PROJECT,
        env={"PYTHONPATH": str(PROJECT / "src"), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "端点判定 16 个" in proc.stdout
    assert (tmp_path / "assignments.csv").exists()
