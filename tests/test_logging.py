"""T47 可观测性：逐行合法JSON / 错误码在码表内 / 日志无凭据。"""

from __future__ import annotations

import json
from pathlib import Path

from delivery_locate.config import load_config
from delivery_locate.observability import VALID_CODES, StructuredLogger, write_run_summary


def test_逐行合法JSON(tmp_path):
    logger = StructuredLogger(tmp_path / "batch.log")
    logger.log("batch", event="start", order_count=3)
    logger.log("batch", event="done", error_code="SPACE_FETCH_INCOMPLETE")
    for line in (tmp_path / "batch.log").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        assert "ts" in rec and "phase" in rec


def test_错误码在码表内(tmp_path):
    logger = StructuredLogger(tmp_path / "batch.log")
    rec = logger.log("x", error_code="NOT_A_REAL_CODE")
    assert rec["error_code"] in VALID_CODES
    assert logger.log("x", error_code="WB_VERSION_422")["error_code"] in VALID_CODES


def test_日志不含凭据(tmp_path):
    secret = "sk-SECRET-XYZ"
    cfg = load_config(env={"LLM_API_KEY": secret})
    logger = StructuredLogger(tmp_path / "batch.log", cfg)
    logger.log("batch", note=f"key={secret}")
    assert secret not in (tmp_path / "batch.log").read_text(encoding="utf-8")


def test_运行摘要落盘(tmp_path):
    p = write_run_summary({"assigned": 5}, tmp_path / "out")
    assert json.loads(p.read_text(encoding="utf-8"))["assigned"] == 5
