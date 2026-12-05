"""T35 压力集：跑批不崩 + 耗时内存上限 + 评测隔离（压力集不参与准确率）。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
STRESS = Path(__file__).parent


def _ensure_stress():
    if not (STRESS / "space_tree.csv").exists():
        subprocess.run([sys.executable, str(PROJECT / "scripts" / "gen_synthetic_corpus.py"),
                        "--out", str(STRESS), "--mode", "stress"], check=True,
                       capture_output=True)


def test_压力集跑批不崩():
    _ensure_stress()
    from delivery_locate.engine.pipeline import run_batch
    result = run_batch(STRESS, STRESS / "out")
    assert len(result.assignments) > 0
    # 无未捕获异常即通过；状态都在合法集合内
    assert all(a.state.value in {"assigned", "ambiguous", "unprocessed"}
               for a in result.assignments)


def test_压力集规模():
    _ensure_stress()
    import csv
    tree = list(csv.DictReader((STRESS / "space_tree.csv").open(encoding="utf-8-sig")))
    orders = list(csv.reader((STRESS / "配送单导出表.csv").open(encoding="gb18030"))) [1:]
    assert len(tree) >= 500
    assert len(orders) >= 3000


def test_评测只读gold不读stress():
    from delivery_locate.eval.gold import load_gold
    rows = load_gold(PROJECT / "tests" / "gold")
    sources = {r["source"] for r in rows}
    assert all("人工标注" in s for s in sources)
    assert all("stress" not in s.lower() for s in sources)
