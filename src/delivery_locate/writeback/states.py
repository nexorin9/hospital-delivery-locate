"""写回状态机（T43）：pending 队列 + 未确认行跳过 + 幂等复跑（安全侧）。

安全侧原则：宁可少写不可错写。commit 只接受 confirmed=true ∧ confirmed_by ∧
confirmed_at 三者齐全；未确认行跳过并计 CONFIRM_MISSING；422 与 5xx 耗尽转
pending_writeback，绝不静默改数据或覆盖已确认的本地结果。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..errors import ErrorCode
from ..models import AssignState


@dataclass
class CommitOutcome:
    accepted: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    pending: list[dict] = field(default_factory=list)
    written: list[dict] = field(default_factory=list)
    reused: list[dict] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "confirmed_rows": len(self.accepted),
            "skipped_unconfirmed": len(self.skipped),
            "pending_writeback": len(self.pending),
            "written_back": len(self.written),
            "idempotent_reused": len(self.reused),
        }


def is_confirmable(row: dict) -> tuple[bool, str]:
    """确认闸门：confirmed=true ∧ confirmed_by ∧ confirmed_at 三者齐全。"""
    if not row.get("confirmed", False):
        return False, ErrorCode.CONFIRM_MISSING.value
    if not str(row.get("confirmed_by", "")).strip():
        return False, ErrorCode.CONFIRM_MISSING.value
    if not str(row.get("confirmed_at", "")).strip():
        return False, ErrorCode.CONFIRM_MISSING.value
    # 状态必须是 confirmed 或可被人工确认推进的判定态。
    state = row.get("state", "")
    if state not in {AssignState.CONFIRMED.value, AssignState.ASSIGNED.value,
                     AssignState.AMBIGUOUS.value}:
        return False, "CONFIRM_STATE_INVALID"
    return True, ""


def filter_confirmable(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """返回 (可提交行, 被跳过行（附原因码）)。"""
    accepted, skipped = [], []
    for row in rows:
        ok, code = is_confirmable(row)
        if ok:
            accepted.append(row)
        else:
            skipped.append({**row, "skip_reason": code})
    return accepted, skipped


def next_state_on_failure(error_code: str) -> str:
    """失败 → 状态：422 / 重试耗尽 → pending_writeback。"""
    if error_code in {ErrorCode.WB_VERSION_422.value, ErrorCode.WB_RETRY_EXHAUSTED.value}:
        return AssignState.PENDING_WRITEBACK.value
    return AssignState.PENDING_WRITEBACK.value


def assert_commit_allowed(model_available: bool) -> None:
    """降级态 commit 直接拒绝执行（规则 R7）。"""
    if not model_available:
        raise PermissionError(
            f"{ErrorCode.MODEL_UNREACHABLE.value}: 模型不可达，降级态禁止 commit 写回"
        )


class PendingQueue:
    """pending_writeback 队列：下一批 commit 先重放，成功转 written_back，失败保留计龄。"""

    def __init__(self, path: str | None = None):
        self.path = path
        self.items: list[dict] = []
        self.ages: dict[str, int] = {}

    def add(self, item: dict) -> None:
        key = item.get("idempotency_key", "")
        if key and key not in {i.get("idempotency_key") for i in self.items}:
            self.items.append(item)
            self.ages[key] = 0

    def replay(self, write_fn) -> tuple[list[dict], list[dict]]:
        """重放：write_fn(item) → WritebackResult；成功移除，失败计龄保留。"""
        done, remain = [], []
        for item in self.items:
            key = item.get("idempotency_key", "")
            result = write_fn(item)
            if getattr(result, "ok", False):
                done.append(item)
            else:
                self.ages[key] = self.ages.get(key, 0) + 1
                remain.append({**item, "age": self.ages[key]})
        self.items = [i for i in self.items if not any(
            d.get("idempotency_key") == i.get("idempotency_key") for d in done
        )]
        return done, remain
