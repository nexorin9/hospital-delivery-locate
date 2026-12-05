"""可观测性（T47）：结构化日志 + 稳定错误码 + 运行摘要落盘。

每行 JSON（时间、阶段、order_no、状态、耗时、候选数、model_degraded、error_code），
落 round 根目录 logs/（不落项目子目录）。日志脱敏：不打印凭据、不打印患者明细。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import Config, is_secret
from .errors import ErrorCode

VALID_CODES = {e.value for e in ErrorCode} | {
    "STATE_TRANSITION_ILLEGAL", "CONFIRM_STATE_INVALID", "WB_CONFIG_MISSING",
    "TREE_PATH_INCONSISTENT", "WB_HTTP_400", "WB_HTTP_401",
}


class StructuredLogger:
    """逐行 JSON 日志；错误码取值受码表约束。"""

    def __init__(self, path: str | Path, config: Config | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.config = config
        self._lock = threading.Lock()

    def log(self, phase: str, **fields) -> dict:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "phase": phase,
        }
        record.update(fields)
        if "error_code" in record and record["error_code"]:
            code = record["error_code"]
            if code not in VALID_CODES and not code.startswith("WB_HTTP_"):
                # 非码表内的错误码拒绝写入，避免码表漂移。
                record["error_code"] = "LAYER_STRUCTURE"
        line = json.dumps(record, ensure_ascii=False)
        line = self._redact(line)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return record

    def _redact(self, line: str) -> str:
        if self.config is None:
            return line
        for key, value in self.config.values.items():
            if is_secret(key) and value and value in line:
                line = line.replace(value, "******")
        return line


def write_run_summary(summary: dict, out_dir: str | Path) -> Path:
    """运行摘要落 out/<日期>/run-summary.json（供复盘与截图引用）。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "run-summary.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
