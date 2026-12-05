"""T4 金标准夹具自检：用例数 / 负样本占比 / 字段齐全 / 无重复编号。"""

from __future__ import annotations

import json
from pathlib import Path

GOLD = Path(__file__).parent / "gold" / "gold_cases.jsonl"
REQUIRED = {
    "case_id", "input", "expected_verdict", "expected_basis",
    "is_negative", "source", "tree_version",
}


def _rows():
    return [json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_用例数不少于50():
    rows = _rows()
    print(f"gold cases = {len(rows)}")
    assert len(rows) >= 50


def test_负样本占比不少于50():
    rows = _rows()
    neg = sum(1 for r in rows if r["is_negative"])
    ratio = neg / len(rows)
    print(f"negative = {neg}/{len(rows)} = {ratio:.1%}")
    assert ratio >= 0.5


def test_字段齐全():
    for row in _rows():
        assert REQUIRED <= set(row), f"{row.get('case_id')} 缺字段"
        assert "text" in row["input"]
        assert row["expected_verdict"] in {"assigned", "ambiguous", "unprocessed"}
        assert isinstance(row["is_negative"], bool)
        assert row["expected_basis"].strip(), "每条都要写明判定依据"


def test_无重复编号():
    ids = [r["case_id"] for r in _rows()]
    assert len(ids) == len(set(ids))


def test_正例都有权威码负例都无码():
    for row in _rows():
        if row["expected_verdict"] == "assigned":
            assert row["expected_code"], f"{row['case_id']} 正例缺期望码"
            assert row["is_negative"] is False
        else:
            assert row["expected_code"] == ""
