"""未处理判定与清单（判定引擎 15/17）。

字段缺失 / 零命中 / 描述不可判定 → unprocessed，给可枚举原因码；原因码到人话
由 errors.reason_text 提供。实现「判不了」清单四条显式路径。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..errors import reason_text

TIME_VAGUE_RE = re.compile(r"快到|马上|一会儿|稍后|待会|尽快|随即")


@dataclass
class UnprocessedReport:
    rows: list[dict] = field(default_factory=list)

    def add(self, order_no: str, endpoint: str, text: str, reason_code: str,
            raw_row_no: int = 0) -> dict:
        row = {
            "订单号": order_no, "端点": endpoint, "描述": text,
            "原因码": reason_code, "原因文案": reason_text(reason_code),
            "文件行号": raw_row_no,
        }
        self.rows.append(row)
        return row


def classify_unprocessable(text: str) -> str:
    """判不了清单的显式原因码。"""
    if not text or not text.strip():
        return "REASON_EMPTY_TEXT"
    if TIME_VAGUE_RE.search(text):
        return "REASON_TIME_VAGUE"
    return "REASON_ZERO_HIT"
