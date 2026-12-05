"""内部结构真源：空间树 / 配送单 / 指派结果 / 六态状态机。

形态沿用「层级树 + 父子索引 + 受控候选集」：空间资产是一棵树，配送单是一张
单据，指派是一次判定结果。位置码 ``code`` 是唯一权威标识，``name`` 只作显示，
**永不按 name 写回**；同名不同码靠 ``parent_code`` 全链消歧。

本文件在 T6 补全为完整契约：六态 + 唯一合法迁移表。后续任务在其上加深语义，
不重建结构。字段规范校验显式报错，缺 code / tree_version / level 非法一律拒绝。
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .errors import ErrorCode

# --------------------------------------------------------------------------
# 枚举与状态机
# --------------------------------------------------------------------------


class AssignState(str, Enum):
    """指派状态六态（唯一真源）。"""

    ASSIGNED = "assigned"
    AMBIGUOUS = "ambiguous"
    UNPROCESSED = "unprocessed"
    CONFIRMED = "confirmed"
    WRITTEN_BACK = "written_back"
    PENDING_WRITEBACK = "pending_writeback"


class SpaceLevel(str, Enum):
    """空间资产层级。"""

    CAMPUS = "campus"
    BUILDING = "building"
    FLOOR = "floor"
    DEPARTMENT = "department"
    ROOM = "room"

    @property
    def depth(self) -> int:
        return _LEVEL_DEPTH[self]


_LEVEL_DEPTH = {
    SpaceLevel.CAMPUS: 0,
    SpaceLevel.BUILDING: 1,
    SpaceLevel.FLOOR: 2,
    SpaceLevel.DEPARTMENT: 3,
    SpaceLevel.ROOM: 4,
}

LEVEL_ORDER = [
    SpaceLevel.CAMPUS,
    SpaceLevel.BUILDING,
    SpaceLevel.FLOOR,
    SpaceLevel.DEPARTMENT,
    SpaceLevel.ROOM,
]

#: 唯一合法迁移表。未列出的源→目标一律非法。
ALLOWED_TRANSITIONS: dict[AssignState, set[AssignState]] = {
    AssignState.ASSIGNED: {AssignState.CONFIRMED, AssignState.PENDING_WRITEBACK},
    AssignState.AMBIGUOUS: {AssignState.CONFIRMED, AssignState.PENDING_WRITEBACK},
    AssignState.UNPROCESSED: {AssignState.ASSIGNED, AssignState.PENDING_WRITEBACK},
    AssignState.CONFIRMED: {AssignState.WRITTEN_BACK, AssignState.PENDING_WRITEBACK},
    AssignState.PENDING_WRITEBACK: {AssignState.WRITTEN_BACK},
    AssignState.WRITTEN_BACK: set(),
}

#: 非法迁移的稳定错误码（供 CLI / 日志 / 测试断言）。
ILLEGAL_TRANSITION_CODE = "STATE_TRANSITION_ILLEGAL"


class IllegalTransitionError(ValueError):
    """非法状态迁移。"""

    def __init__(self, src: AssignState, dst: AssignState):
        self.src = src
        self.dst = dst
        self.code = ILLEGAL_TRANSITION_CODE
        super().__init__(
            f"{ILLEGAL_TRANSITION_CODE}: 不允许 {src.value} → {dst.value} 的状态迁移"
        )


def can_transition(src: AssignState, dst: AssignState) -> bool:
    return dst in ALLOWED_TRANSITIONS.get(src, set())


def transition(state: AssignState, dst: AssignState) -> AssignState:
    """执行一次合法迁移，非法即抛 ``IllegalTransitionError``。"""
    if not can_transition(state, dst):
        raise IllegalTransitionError(state, dst)
    return dst


# --------------------------------------------------------------------------
# 空间资产
# --------------------------------------------------------------------------


class SpaceNode(BaseModel):
    """空间资产台账里的一条节点。``code`` 唯一权威；``name`` 只作显示。"""

    code: str
    name: str
    parent_code: str = ""
    level: SpaceLevel
    aliases: list[str] = Field(default_factory=list)
    status: str = "active"
    tree_version: str = ""
    # 判定引擎扩展字段（T14/T15/T18）
    campus_code: str = ""          # 所属院区 code（跨院区同码消歧用）
    orphan: bool = False           # 父码缺失
    blocked_by_conflict: bool = False  # 同层同名冲突子树
    conflict_reason: str = ""      # 排除理由
    guidelines: list[str] = Field(default_factory=list)  # 派送须知/禁送区/接收时段

    @field_validator("code")
    @classmethod
    def _code_nonempty(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("SpaceNode.code 不得为空")
        return value

    @field_validator("tree_version")
    @classmethod
    def _version_nonempty(cls, value: str) -> str:
        # 空 tree_version 在加载期即拒绝，避免写回时无版本可绑定。
        if not value or not value.strip():
            raise ValueError("SpaceNode.tree_version 不得为空")
        return value

    @field_validator("level", mode="before")
    @classmethod
    def _level_valid(cls, value: Any) -> Any:
        if isinstance(value, SpaceLevel):
            return value
        try:
            return SpaceLevel(str(value))
        except ValueError as exc:
            raise ValueError(
                f"SpaceNode.level 取值非法：{value!r}，允许 "
                f"{'/'.join(s.value for s in SpaceLevel)}"
            ) from exc

    @field_validator("status")
    @classmethod
    def _status_valid(cls, value: str) -> str:
        if value not in {"active", "decommissioned"}:
            raise ValueError(f"SpaceNode.status 取值非法：{value!r}")
        return value


class SpaceTree(BaseModel):
    """空间资产树：节点索引 + 父子索引 + 台账版本 + 构建告警。"""

    version: str = ""
    nodes: dict[str, SpaceNode] = Field(default_factory=dict)
    children_index: dict[str, list[str]] = Field(default_factory=dict)
    build_errors: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)  # T15 同层同名冲突

    def node(self, code: str) -> SpaceNode:
        return self.nodes[code]

    def children(self, code: str) -> list[SpaceNode]:
        return [self.nodes[c] for c in self.children_index.get(code, []) if c in self.nodes]

    def ancestors(self, code: str) -> list[SpaceNode]:
        """自下而上的祖先链（不含自身）；遇环即停，不死循环。"""
        out: list[SpaceNode] = []
        seen: set[str] = set()
        current = self.nodes[code].parent_code if code in self.nodes else ""
        while current:
            if current in seen:
                break
            seen.add(current)
            node = self.nodes.get(current)
            if node is None:
                break
            out.append(node)
            current = node.parent_code
        return out

    def path(self, code: str) -> list[SpaceNode]:
        return list(reversed(self.ancestors(code))) + [self.nodes[code]]

    def path_codes(self, code: str) -> list[str]:
        return [n.code for n in self.path(code)]

    def active_nodes(self) -> list[SpaceNode]:
        return [
            n for n in self.nodes.values()
            if n.status == "active" and not n.orphan and not n.blocked_by_conflict
        ]

    def descendants(self, code: str) -> list[SpaceNode]:
        """递归子孙链（T18）。"""
        out: list[SpaceNode] = []
        seen: set[str] = {code}
        stack = list(self.children_index.get(code, []))
        while stack:
            child = stack.pop(0)
            if child in seen or child not in self.nodes:
                continue
            seen.add(child)
            out.append(self.nodes[child])
            stack.extend(self.children_index.get(child, []))
        return out


# --------------------------------------------------------------------------
# 配送单与指派
# --------------------------------------------------------------------------


class DeliveryOrder(BaseModel):
    """一条配送单。``raw_row_no`` 保留物理行号，指向原表哪一行。"""

    order_no: str
    start_text: str = ""
    end_text: str = ""
    meal_shift: str = ""
    dept: str = ""
    deadline: str = ""
    remark: str = ""
    raw_row_no: int = 0
    raw_row_nos: list[int] = Field(default_factory=list)  # T11 合并单元格全部物理行号
    headers: list[str] = Field(default_factory=list)      # T11 多表头告警


class QuoteSpan(BaseModel):
    """原话字符偏移锚点：``text[span.start:span.end]`` 必须逐字符等于 ``text``。"""

    start: int
    end: int
    text: str
    field: str = ""


class ScoreDetail(BaseModel):
    """可解释打分的一条分量（T21）。"""

    dimension: str
    weight: float
    value: float
    basis: str = ""


class ModelMeta(BaseModel):
    """模型调用审计元数据（T32）。"""

    call_id: str = ""
    model: str = ""
    base_url: str = ""
    elapsed_ms: int = 0
    candidate_count: int = 0
    degraded: bool = False
    parse_level: str = ""
    input_hash: str = ""


class Assignment(BaseModel):
    """一个端点（起点/终点各算一次）的指派结果。"""

    order_no: str
    endpoint: str
    source_text: str = ""
    code: str = ""
    matched_name: str = ""
    quote_span: Optional[QuoteSpan] = None
    candidates: list[str] = Field(default_factory=list)
    excluded_siblings: list[str] = Field(default_factory=list)
    exclusion_reasons: dict[str, str] = Field(default_factory=dict)
    tree_version: str = ""
    state: AssignState = AssignState.UNPROCESSED
    reason: str = ""
    reason_code: str = ""
    confidence: float = 0.0
    score_details: list[ScoreDetail] = Field(default_factory=list)
    suspect: bool = False
    inconsistencies: list[str] = Field(default_factory=list)
    model_meta: ModelMeta = Field(default_factory=ModelMeta)
    confirmed: bool = False
    confirmed_by: str = ""
    confirmed_at: str = ""
    idempotency_key: str = ""
    route_no: str = ""
    accepted_at: str = ""
    segment_no: int = 0  # T29 一格多地址拆分后的端点序号

    @model_validator(mode="after")
    def _assigned_requires_anchor_and_version(self) -> "Assignment":
        # 规则 R3：缺锚点或 tree_version 不得标 assigned。
        if self.state == AssignState.ASSIGNED:
            if self.quote_span is None or not self.code or not self.tree_version:
                raise ValueError(
                    "Assignment 状态为 assigned 必须同时具备 code / quote_span / tree_version"
                )
        return self
