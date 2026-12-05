"""歧义判定与清单（判定引擎 15/17）。

同层多解 → ambiguous，输出被排除的同层兄弟及逐条排除理由；歧义与未处理互斥，
并集覆盖全部未指派行。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import SpaceTree


@dataclass
class AmbiguityReport:
    rows: list[dict] = field(default_factory=list)

    def add(self, order_no: str, endpoint: str, text: str, candidates: list[str],
            tree: SpaceTree, reason: str = "") -> dict:
        excluded: dict[str, str] = {}
        for code in candidates:
            if code not in tree.nodes:
                continue
            node = tree.nodes[code]
            children = tree.children(code)
            if children:
                excluded[code] = f"与同层 {len(children)} 个节点并列，无法唯一指派"
            else:
                excluded[code] = "同层多解之一，暂不指派"
        row = {
            "订单号": order_no, "端点": endpoint, "描述": text,
            "候选集": list(candidates), "被排除兄弟节点": sorted(excluded),
            "排除理由": excluded, "判定说明": reason or "同层多解，交人工确认",
        }
        self.rows.append(row)
        return row
