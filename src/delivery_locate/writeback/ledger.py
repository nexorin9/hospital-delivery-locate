"""sqlite 幂等台账（T42）。

规则 R6：同一订单同一指派只允许生成一条路线单。台账跨批次保留，且可从导出包
审计 json 重建 —— 台账是缓存不是事实来源，事实在配送调度系统与导出包里。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

DEFAULT_LEDGER = Path(".state") / "writeback_ledger.sqlite"


def idempotency_key(order_no: str, start_code: str, end_code: str) -> str:
    """幂等键 = sha256(order_no|start_code|end_code)，与写回请求头一致。"""
    import hashlib
    return hashlib.sha256(f"{order_no}|{start_code}|{end_code}".encode("utf-8")).hexdigest()


class Ledger:
    """幂等台账：idempotency_key 唯一约束。"""

    def __init__(self, path: str | Path = DEFAULT_LEDGER):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _init(self) -> None:
        with self._conn() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS writeback ("
                "idempotency_key TEXT PRIMARY KEY, "
                "order_no TEXT NOT NULL, route_no TEXT NOT NULL, "
                "tree_version TEXT, written_at TEXT)"
            )

    def lookup(self, key: str) -> str | None:
        """命中返回既有 route_no，未命中返回 None。"""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT route_no FROM writeback WHERE idempotency_key=?", (key,)
            ).fetchone()
        return row[0] if row else None

    def record(self, key: str, order_no: str, route_no: str,
               tree_version: str = "", written_at: str = "") -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO writeback VALUES (?,?,?,?,?)",
                (key, order_no, route_no, tree_version, written_at),
            )

    def count(self) -> int:
        with self._conn() as conn:
            return conn.execute("SELECT COUNT(*) FROM writeback").fetchone()[0]

    def rebuild_from_audit(self, audit_path: str | Path) -> int:
        """从审计 json 重建台账；返回写入行数。重建后幂等行为与重建前一致。"""
        data = json.loads(Path(audit_path).read_text(encoding="utf-8"))
        entries = data.get("assignments", data) if isinstance(data, dict) else data
        n = 0
        for item in entries:
            key = item.get("idempotency_key", "")
            route = item.get("route_no", "")
            if not key or not route:
                continue
            before = self.count()
            self.record(key, item.get("order_no", ""), route,
                        item.get("tree_version", ""), item.get("accepted_at", ""))
            if self.count() > before:
                n += 1
        return n
