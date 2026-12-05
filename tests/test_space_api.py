"""T7 空间树接口 adapter：字段规范 + 失败路径 + 分页中断。"""

from __future__ import annotations

import httpx
import pytest

from delivery_locate.config import load_config
from delivery_locate.ingest.common import SchemaFieldRenamed
from delivery_locate.ingest.space_api import ApiSpaceAdapter
from delivery_locate.ingest.space_file import SpaceFetchIncomplete

ITEM = {"code": "BLD-1", "name": "外科楼", "parent_code": "CAMPUS-1", "level": "building",
        "aliases": "外外科楼", "status": "active", "tree_version": "V1"}
CAMPUS = {"code": "CAMPUS-1", "name": "主院区", "parent_code": "", "level": "campus",
          "aliases": "", "status": "active", "tree_version": "V1"}


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_正常取数():
    seen = {"n": 0}
    def handler(req):
        seen["n"] += 1
        return httpx.Response(200, json={"items": [CAMPUS, ITEM], "next_cursor": ""})
    cfg = load_config(env={"SPACE_BASE_URL": "http://space", "SPACE_API_TOKEN": "t"})
    tree = ApiSpaceAdapter(cfg, client=_client(handler)).fetch()
    assert "BLD-1" in tree.nodes
    assert tree.version == "V1"


def test_字段改名显式报错():
    def handler(req):
        bad = {k: v for k, v in ITEM.items() if k != "code"}
        bad["location_code"] = "BLD-1"
        return httpx.Response(200, json={"items": [bad], "next_cursor": ""})
    cfg = load_config(env={"SPACE_BASE_URL": "http://space"})
    with pytest.raises(SchemaFieldRenamed) as exc:
        ApiSpaceAdapter(cfg, client=_client(handler)).fetch()
    assert "code" in exc.value.missing


@pytest.mark.parametrize("status,word", [(401, "401"), (403, "403"), (404, "404"), (500, "500")])
def test_http失败路径(status, word):
    def handler(req):
        return httpx.Response(status, json={})
    cfg = load_config(env={"SPACE_BASE_URL": "http://space"})
    with pytest.raises(SpaceFetchIncomplete) as exc:
        ApiSpaceAdapter(cfg, client=_client(handler)).fetch()
    assert word in str(exc.value)
    assert exc.value.code == "SPACE_FETCH_INCOMPLETE"


def test_分页中断返回_incomplete_候选集为空():
    seen = {"n": 0}
    def handler(req):
        seen["n"] += 1
        return httpx.Response(200, json={"items": [CAMPUS], "next_cursor": "same"})
    cfg = load_config(env={"SPACE_BASE_URL": "http://space"})
    with pytest.raises(SpaceFetchIncomplete):
        ApiSpaceAdapter(cfg, client=_client(handler)).fetch()
    assert seen["n"] == 2  # 游标未推进，第二次即中断


def test_断网不可达显式报错():
    def handler(req):
        raise httpx.ConnectError("network down")
    cfg = load_config(env={"SPACE_BASE_URL": "http://space"})
    with pytest.raises(SpaceFetchIncomplete) as exc:
        ApiSpaceAdapter(cfg, client=_client(handler)).fetch()
    assert "拒绝跑批" in str(exc.value)
