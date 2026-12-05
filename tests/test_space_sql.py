"""T8 只读 SQL 视图 adapter：只读断言 + 五条失败路径。"""

from __future__ import annotations

import pytest

from delivery_locate.config import load_config
from delivery_locate.ingest.common import SchemaFieldRenamed
from delivery_locate.ingest.space_file import SpaceFetchIncomplete
from delivery_locate.ingest.space_sql import (
    FORBIDDEN_SQL_KEYWORDS, READ_ONLY_SQL, SqlPermissionError, SqlSpaceAdapter,
)

ROWS = [
    {"code": "CAMPUS-1", "name": "主院区", "parent_code": "", "level": "campus",
     "alias_list": "本部", "status": "active", "tree_version": "V1"},
    {"code": "BLD-1", "name": "外科楼", "parent_code": "CAMPUS-1", "level": "building",
     "alias_list": "外一|外外科楼", "status": "active", "tree_version": "V1"},
]


def _adapter(executor):
    cfg = load_config(env={"SPACE_DB_DSN": "postgresql://x", "SPACE_DB_USER": "ro",
                           "SPACE_DB_PASSWORD": "p"})
    return SqlSpaceAdapter(cfg, executor=executor)


def test_只读断言拦下写操作():
    a = _adapter(lambda sql: ROWS)
    for kw in FORBIDDEN_SQL_KEYWORDS:
        with pytest.raises(AssertionError):
            a._assert_read_only(f"SELECT ...; {kw} INTO x")
    # 正常 SQL 不含写关键字
    a._assert_read_only(READ_ONLY_SQL)


def test_执行的SQL无写关键字():
    seen = {}
    def executor(sql):
        seen["sql"] = sql
        return ROWS
    _adapter(executor).fetch()
    assert "SELECT" in seen["sql"] and "v_space_location" in seen["sql"]
    for kw in FORBIDDEN_SQL_KEYWORDS:
        assert kw not in seen["sql"].upper()


def test_alias_list归一为aliases():
    tree = _adapter(lambda sql: ROWS).fetch()
    assert tree.nodes["BLD-1"].aliases == ["外一", "外外科楼"]


def test_连不上与无权限():
    def no_perm(sql):
        raise PermissionError("read denied")
    with pytest.raises(SqlPermissionError):
        _adapter(no_perm).fetch()
    with pytest.raises(SpaceFetchIncomplete):
        _adapter(lambda sql: None).fetch()  # 无 DSN 场景另测


def test_查询超时():
    def timeout(sql):
        raise TimeoutError()
    with pytest.raises(SpaceFetchIncomplete):
        _adapter(timeout).fetch()


def test_字段被改名():
    bad = [{k: v for k, v in r.items() if k != "code"} for r in ROWS]
    with pytest.raises(SchemaFieldRenamed):
        _adapter(lambda sql: bad).fetch()


def test_字符集乱码():
    def garbled(sql):
        raise UnicodeDecodeError("utf-8", b"", 0, 1, "bad")
    with pytest.raises(SpaceFetchIncomplete) as exc:
        _adapter(garbled).fetch()
    assert "乱码" in str(exc.value)


def test_缺_DSN_拒绝():
    cfg = load_config(env={})
    with pytest.raises(SpaceFetchIncomplete):
        SqlSpaceAdapter(cfg, executor=lambda sql: ROWS).fetch()
