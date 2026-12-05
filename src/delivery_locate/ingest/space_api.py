"""空间树 adapter（读侧 A）：正式接口 GET /api/v1/locations + 失败路径。

凭据从环境变量读，绝不硬编码。失败（超时/401/403/404/分页中断）显式报错而非
返回空候选集 —— 空候选集会让下游把「接口挂了」误判成「地址写错」。
"""

from __future__ import annotations

import httpx

from ..config import Config
from ..models import SpaceLevel, SpaceNode, SpaceTree
from ..tree.builder import build_tree
from .common import check_space_fields
from .space_file import SpaceFetchIncomplete


class ApiSpaceAdapter:
    """正式接口 adapter，共享 fetch() 协议。"""

    def __init__(self, config: Config, client: httpx.Client | None = None,
                 as_of: str = "", max_pages: int = 1000):
        self.config = config
        self._client = client
        self.as_of = as_of
        self.max_pages = max_pages

    def _base_url(self) -> str:
        return self.config.get("SPACE_BASE_URL", "").rstrip("/")

    def _token(self) -> str:
        return self.config.get("SPACE_API_TOKEN", "")

    def fetch(self) -> SpaceTree:
        base = self._base_url()
        if not base:
            raise SpaceFetchIncomplete("SPACE_BASE_URL 未配置，候选集不完整，拒绝跑批")
        headers = {"Authorization": f"Bearer {self._token()}"}
        client = self._client or httpx.Client(timeout=10.0)
        rows: list[dict] = []
        cursor = ""
        page = 0
        while page < self.max_pages:
            page += 1
            params = {"tree": "hospital", "as_of": self.as_of, "cursor": cursor}
            try:
                resp = client.get(base + "/api/v1/locations", params=params, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise SpaceFetchIncomplete(
                    f"空间资产接口第 {page} 页请求失败（{type(exc).__name__}），"
                    "候选集不完整，拒绝跑批"
                ) from exc
            if resp.status_code == 401:
                raise SpaceFetchIncomplete("空间资产接口 401 令牌过期，拒绝跑批")
            if resp.status_code == 403:
                raise SpaceFetchIncomplete("空间资产接口 403 无权限，拒绝跑批")
            if resp.status_code == 404:
                raise SpaceFetchIncomplete("空间资产接口 404 路径不存在，拒绝跑批")
            if resp.status_code >= 500:
                raise SpaceFetchIncomplete(
                    f"空间资产接口第 {page} 页 {resp.status_code}，候选集不完整，拒绝跑批"
                )
            if resp.status_code >= 400:
                raise SpaceFetchIncomplete(f"空间资产接口 {resp.status_code}，拒绝跑批")
            if page == 1:
                check_space_fields(resp.json().get("items", [])[:1], "空间资产接口")
            data = resp.json()
            items = data.get("items", [])
            rows.extend(items)
            next_cursor = data.get("next_cursor", "")
            if not next_cursor:
                return rows_to_tree(rows)
            if next_cursor == cursor:
                raise SpaceFetchIncomplete(
                    f"空间资产接口第 {page} 页分页中断（游标未推进），候选集不完整，拒绝跑批"
                )
            cursor = next_cursor
        raise SpaceFetchIncomplete(f"空间资产接口分页超过 {self.max_pages} 页，拒绝跑批")


def rows_to_tree(rows: list[dict]) -> SpaceTree:
    """接口 JSON 行 → SpaceTree（与文件路、SQL 路同字段形态）。"""
    nodes = []
    for raw in rows:
        code = str(raw.get("code", "")).strip()
        if not code:
            continue
        try:
            level = SpaceLevel(str(raw.get("level", "")))
        except ValueError:
            continue
        aliases = raw.get("aliases", [])
        if isinstance(aliases, str):
            aliases = [a for a in aliases.replace("|", ";").replace(",", ";").split(";") if a.strip()]
        nodes.append(SpaceNode(
            code=code, name=str(raw.get("name", "")).strip(),
            parent_code=str(raw.get("parent_code", "")).strip(), level=level,
            aliases=[str(a).strip() for a in aliases if str(a).strip()],
            status=str(raw.get("status", "active")).strip() or "active",
            tree_version=str(raw.get("tree_version", "")).strip() or "UNVERSIONED",
        ))
    if not nodes:
        raise SpaceFetchIncomplete("接口返回 0 个有效节点，候选集不完整，拒绝跑批")
    return build_tree(nodes)
