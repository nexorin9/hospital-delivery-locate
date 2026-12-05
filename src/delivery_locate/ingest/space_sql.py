"""空间树 adapter（读侧 C）：只读 SQL 视图 v_space_location + 失败路径。

只读账号无权限、视图字段被改、跨库字符集是三类典型坑。写死只读断言：
实际执行的 SQL 字符串不得出现 INSERT/UPDATE/DELETE。
"""

from __future__ import annotations

from ..config import Config
from ..models import SpaceLevel, SpaceNode, SpaceTree
from ..tree.builder import build_tree
from .common import check_space_fields
from .space_file import SpaceFetchIncomplete

READ_ONLY_SQL = (
    "SELECT code, name, parent_code, level, alias_list, status, tree_version "
    "FROM v_space_location WHERE status='active'"
)

FORBIDDEN_SQL_KEYWORDS = ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE")


class SqlPermissionError(Exception):
    """只读账号无权限 / 连不上。"""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class SqlSpaceAdapter:
    """只读视图 adapter，共享 fetch() 协议。``executor`` 是可注入的查询函数。"""

    def __init__(self, config: Config, executor=None):
        self.config = config
        self.executor = executor
        self.last_sql = ""

    def _assert_read_only(self, sql: str) -> None:
        upper = sql.upper()
        for kw in FORBIDDEN_SQL_KEYWORDS:
            if kw in upper:
                raise AssertionError(f"只读视图查询里出现了写操作关键字 {kw}，已拦截")

    def fetch(self) -> SpaceTree:
        dsn = self.config.get("SPACE_DB_DSN", "")
        if not dsn:
            raise SpaceFetchIncomplete("SPACE_DB_DSN 未配置，候选集不完整，拒绝跑批")
        sql = READ_ONLY_SQL
        self._assert_read_only(sql)
        self.last_sql = sql
        if self.executor is None:
            raise SqlPermissionError("未注入只读查询执行器，无法连接空间资产库")
        try:
            rows = self.executor(sql)
        except PermissionError as exc:
            raise SqlPermissionError(f"只读账号无权限：{exc}") from exc
        except TimeoutError as exc:
            raise SpaceFetchIncomplete("空间资产库查询超时，候选集不完整，拒绝跑批") from exc
        except UnicodeDecodeError as exc:
            raise SpaceFetchIncomplete("空间资产库非 UTF-8 字符集乱码，拒绝跑批") from exc
        if not rows:
            raise SpaceFetchIncomplete("空间资产库连不上或返回空结果，候选集不完整，拒绝跑批")
        normalized = []
        for raw in rows:
            d = dict(raw)
            # alias_list → aliases（分隔符各异）
            alias_raw = d.get("alias_list", "")
            if isinstance(alias_raw, str):
                d["aliases"] = [a.strip() for a in alias_raw.replace("|", ";").replace(",", ";").split(";") if a.strip()]
            else:
                d["aliases"] = [str(a).strip() for a in (alias_raw or []) if str(a).strip()]
            normalized.append(d)
        check_space_fields(normalized[:1], "只读视图 v_space_location")
        nodes = []
        for raw in normalized:
            try:
                level = SpaceLevel(str(raw.get("level", "")))
            except ValueError:
                continue
            nodes.append(SpaceNode(
                code=str(raw.get("code", "")).strip(),
                name=str(raw.get("name", "")).strip(),
                parent_code=str(raw.get("parent_code", "")).strip(),
                level=level, aliases=raw.get("aliases", []),
                status=str(raw.get("status", "active")).strip() or "active",
                tree_version=str(raw.get("tree_version", "")).strip() or "UNVERSIONED",
            ))
        if not nodes:
            raise SpaceFetchIncomplete("只读视图返回 0 个有效节点，候选集不完整，拒绝跑批")
        return build_tree(nodes)
