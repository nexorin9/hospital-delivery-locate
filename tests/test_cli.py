"""T45-T46 CLI：batch 四件套 / commit·report·eval 退出码语义。"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from delivery_locate.cli import main

PROJECT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT / "tests" / "samples"


def test_batch_subcommand(tmp_path):
    code = main(["batch", "--inbox", str(SAMPLES), "--out", str(tmp_path / "out"),
                 "--no-model"])
    assert code == 0
    out = tmp_path / "out"
    for f in ("站点指派表.xlsx", "歧义待确认.csv", "未处理.csv", "审计.json", "报告.md"):
        assert (out / f).exists(), f
    summary = json.loads((out / "run-summary.json").read_text(encoding="utf-8"))
    with (out / "未处理.csv").open(encoding="utf-8-sig") as fh:
        unp = sum(1 for _ in csv.reader(fh)) - 1
    assert summary["unprocessed"] == unp


def test_batch_exit_code_on_bad_inbox(tmp_path):
    code = main(["batch", "--inbox", str(tmp_path / "nope"), "--out", str(tmp_path / "out")])
    assert code != 0


def test_report_subcommand(tmp_path):
    out = tmp_path / "out"
    main(["batch", "--inbox", str(SAMPLES), "--out", str(out), "--no-model"])
    assert main(["report", "--out", str(out)]) == 0
    assert main(["report", "--out", str(out), "--json"]) == 0


def test_eval_subcommand():
    code = main(["eval", "--gold", str(PROJECT / "tests" / "gold"),
                 "--out", str(PROJECT / "reports" / "gold-matrix.json")])
    assert code == 0


def test_commit_降级态拒绝(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    audit = out / "审计.json"
    audit.write_text(json.dumps({"assignments": [], "degraded": True}), encoding="utf-8")
    code = main(["commit", "--out", str(out), "--ledger", str(tmp_path / "l.sqlite")])
    assert code != 0  # 降级态拒绝


def test_cli_parse():
    from delivery_locate.cli import build_parser
    for cmd in ("batch", "commit", "report", "eval"):
        p = build_parser()
        assert p is not None
