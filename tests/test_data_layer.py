"""T13 数据获取层：断网降级 / 固定seed可复现 / 生成器规模。"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def _run_gen(tmp_path: Path, mode="stress"):
    cmd = [sys.executable, str(PROJECT / "scripts" / "gen_synthetic_corpus.py"),
           "--out", str(tmp_path), "--mode", mode]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc


def _sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_固定seed两次生成sha256相同(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert _run_gen(a).returncode == 0
    assert _run_gen(b).returncode == 0
    assert _sha(a / "space_tree.csv") == _sha(b / "space_tree.csv")
    assert _sha(a / "配送单导出表.csv") == _sha(b / "配送单导出表.csv")


def test_合成语料规模达标(tmp_path):
    _run_gen(tmp_path, "stress")
    import csv
    tree = list(csv.DictReader((tmp_path / "space_tree.csv").open(encoding="utf-8-sig")))
    orders = list(csv.reader((tmp_path / "配送单导出表.csv").open(encoding="gb18030"))) [1:]
    assert len(orders) >= 2000
    assert len(tree) >= 500
    # 同层同名（305房重复）≥20 对
    rooms_305 = [r for r in tree if r["name"] == "305房"]
    assert len(rooms_305) >= 20


def test_断网降级路径可跑通(tmp_path):
    cmd = [sys.executable, str(PROJECT / "scripts" / "fetch_public_corpus.py"),
           "--out", str(tmp_path / "cache"), "--offline"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode == 0
    assert "degraded_source=true" in proc.stdout
    assert (tmp_path / "cache" / "space_tree_seed.csv").exists()


def test_种子语料已存在则复用(tmp_path):
    cmd = [sys.executable, str(PROJECT / "scripts" / "fetch_public_corpus.py"),
           "--out", str(tmp_path / "cache"), "--offline"]
    subprocess.run(cmd, capture_output=True, text=True)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert "复用" in proc.stdout
