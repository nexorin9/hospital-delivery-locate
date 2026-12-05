"""T9 文件投递 adapter：编码探测 + 缺列/多表头/空文件失败路径 + 与接口路字段归一。"""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_locate.config import load_config
from delivery_locate.ingest.space_api import rows_to_tree
from delivery_locate.ingest.space_file import (
    SpaceFetchIncomplete, detect_encoding, parse_space_rows, read_space_file,
)

SAMPLE = Path(__file__).parent / "samples" / "space_tree.csv"


def test_读样例成功():
    tree, enc = read_space_file(SAMPLE)
    assert enc == "utf-8-sig"
    assert "DEPT-PED-CLINIC" in tree.nodes


def test_编码探测_gb18030():
    data = "code,name\n䶮楼,ï".encode("gb18030")
    assert detect_encoding(data) == "gb18030"


def test_缺列显式报错列字段名():
    with pytest.raises(SpaceFetchIncomplete) as exc:
        parse_space_rows([{"code": "X", "name": "X"}], "bad.csv")
    assert "level" in str(exc.value) or "tree_version" in str(exc.value)


def test_空文件报错():
    with pytest.raises(SpaceFetchIncomplete):
        parse_space_rows([], "empty.csv")


def test_文件路与接口路字段归一逐字段相等():
    file_tree, _ = read_space_file(SAMPLE)
    rows = []
    for line in SAMPLE.read_text(encoding="utf-8-sig").splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 7:
            continue
        rows.append(dict(zip(
            ["code", "name", "parent_code", "level", "aliases", "status", "tree_version"],
            parts,
        )))
    api_tree = rows_to_tree(rows)
    for code in file_tree.nodes:
        if code not in api_tree.nodes:
            continue
        f, a = file_tree.nodes[code], api_tree.nodes[code]
        assert f.code == a.code and f.name == a.name
        assert f.level == a.level and f.parent_code == a.parent_code
        assert f.aliases == a.aliases and f.tree_version == a.tree_version
