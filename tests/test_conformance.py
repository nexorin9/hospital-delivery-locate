"""T10 三路取数 conformance：同份样例逐字段相等 + 取数不完整拒绝跑批。"""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_locate.config import load_config
from delivery_locate.ingest.orders_file import read_orders_csv, read_orders_xlsx
from delivery_locate.ingest.space_api import rows_to_tree
from delivery_locate.ingest.space_file import SpaceFetchIncomplete, parse_space_rows
from delivery_locate.ingest.space_sql import SqlSpaceAdapter

SAMPLES = Path(__file__).parent / "samples"
SPACE_CSV = SAMPLES / "space_tree.csv"
XLSX = SAMPLES / "配送单导出表_早班.xlsx"
CSV = SAMPLES / "配送单导出表_早班.csv"


def _space_rows():
    rows = []
    for line in SPACE_CSV.read_text(encoding="utf-8-sig").splitlines()[1:]:
        p = line.split(",")
        if len(p) < 7:
            continue
        rows.append(dict(zip(["code", "name", "parent_code", "level", "aliases",
                              "status", "tree_version"], p)))
    return rows


def _sql_rows():
    out = []
    for r in _space_rows():
        d = dict(r)
        d["alias_list"] = d.pop("aliases")
        out.append(d)
    return out


def test_三路_space_tree_逐字段相等():
    file_tree = parse_space_rows(_space_rows(), "csv")
    api_tree = rows_to_tree(_space_rows())
    cfg = load_config(env={"SPACE_DB_DSN": "postgresql://x"})
    sql_tree = SqlSpaceAdapter(cfg, executor=lambda sql: _sql_rows()).fetch()
    fields = ["code", "name", "parent_code", "level", "aliases", "status", "tree_version"]
    for code in file_tree.nodes:
        f = file_tree.nodes[code]
        for other in (api_tree, sql_tree):
            assert code in other.nodes
            o = other.nodes[code]
            for field in fields:
                assert getattr(f, field) == getattr(o, field), f"{code}.{field} 三路不等"


def test_两路配送单逐字段相等():
    a = read_orders_xlsx(XLSX)
    b = read_orders_csv(CSV)
    assert len(a.orders) == len(b.orders)
    for x, y in zip(a.orders, b.orders):
        assert x.model_dump() == y.model_dump()


def test_任一路取数不完整拒绝跑批():
    with pytest.raises(SpaceFetchIncomplete):
        parse_space_rows([{"code": "X"}], "bad.csv")
    cfg = load_config(env={"SPACE_DB_DSN": "postgresql://x"})
    def timeout(sql):
        raise TimeoutError()
    with pytest.raises(SpaceFetchIncomplete):
        SqlSpaceAdapter(cfg, executor=timeout).fetch()
