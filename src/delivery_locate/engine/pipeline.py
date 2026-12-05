"""端点级编排：一条配送单跑两个端点（起点/终点），产出可核对的指派。

竖切阶段的编排只有五步：**读单 → 召回 → 取最深层 → 唯一即指派 / 多解即拒答
/ 零命中即未处理 → 校验原话锚点**。模型与写回留给后续任务，但位置由这里定死：
判定内核只允许产出三种状态（``assigned`` / ``ambiguous`` / ``unprocessed``），
且缺原话锚点的一律不得标 ``assigned``。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from ..ingest.orders_file import OrderReadResult, read_orders
from ..models import Assignment, AssignState, DeliveryOrder, SpaceTree
from ..tree.loader import load_space_tree_csv
from .consistency import check_consistency
from .locate import verify_quote_span
from .recall import candidates_at_depth, deepest_level, excluded_siblings, recall, recall_full

#: 指派表列（后续导出包在此基础上扩到 14 列）。
ASSIGNMENT_COLUMNS = [
    "订单号",
    "端点",
    "原始描述",
    "位置码",
    "位置名称",
    "命中原话起",
    "命中原话止",
    "命中原话",
    "候选集",
    "被排除兄弟节点",
    "台账版本",
    "状态",
    "判定说明",
]


@dataclass
class BatchResult:
    """一次跑批的结果。"""

    orders: list[DeliveryOrder] = field(default_factory=list)
    assignments: list[Assignment] = field(default_factory=list)
    dirty_rows: list = field(default_factory=list)
    tree: SpaceTree | None = None
    tree_version: str = ""
    out_dir: str = ""
    encoding: str = ""

    def count_by_state(self) -> dict[str, int]:
        counts = {s.value: 0 for s in AssignState}
        for item in self.assignments:
            counts[item.state.value] += 1
        return counts


def locate_endpoint(order: DeliveryOrder, endpoint: str, tree: SpaceTree) -> Assignment:
    """判定一个端点（``start`` / ``end``）。"""
    text = order.start_text if endpoint == "start" else order.end_text
    label = "起点" if endpoint == "start" else "终点"
    assignment = Assignment(
        order_no=order.order_no,
        endpoint=endpoint,
        source_text=text,
        tree_version=tree.version,
    )

    if not text.strip():
        assignment.state = AssignState.UNPROCESSED
        assignment.reason = f"{label}描述为空，无法定位位置"
        return assignment

    candidates = recall(text, tree)
    assignment.candidates = [c.code for c in candidates]
    if not candidates:
        # 规则 R8：原话命中的节点若因同层同名冲突被阻塞，判 ambiguous 并给排除理由，
        # 而不是当作零命中的 unprocessed（「台账自身有冲突」≠「地址写错」）。
        from .locate import find_span
        conflict_hits = [
            node for node in tree.nodes.values()
            if node.blocked_by_conflict and find_span(text, node.name) is not None
        ]
        if conflict_hits:
            assignment.state = AssignState.AMBIGUOUS
            assignment.candidates = sorted(n.code for n in conflict_hits)
            assignment.exclusion_reasons = {
                n.code: n.conflict_reason or "台账同层同名冲突" for n in conflict_hits
            }
            assignment.reason = (
                "台账同层同名冲突（"
                + "、".join(n.name for n in conflict_hits)
                + "），该子树不可指派，交物业核对台账"
            )
            assignment.reason_code = "TREE_AMBIGUOUS_SOURCE"
            return assignment
        assignment.state = AssignState.UNPROCESSED
        assignment.reason = "地址描述未命中台账里任何在册位置"
        assignment.reason_code = "REASON_ZERO_HIT"
        return assignment

    depth = deepest_level(candidates)
    top = candidates_at_depth(candidates, depth)
    if len(top) > 1:
        assignment.state = AssignState.AMBIGUOUS
        assignment.excluded_siblings = [
            sibling
            for candidate in top
            for sibling in excluded_siblings(tree, candidate.code)
        ]
        assignment.reason = (
            f"同层命中 {len(top)} 个在册位置（"
            + "、".join(f"{c.node.name}({c.code})" for c in top)
            + "），无法判定唯一去向"
        )
        return assignment

    chosen = top[0]
    assignment.excluded_siblings = excluded_siblings(tree, chosen.code)
    if not verify_quote_span(text, chosen.span):
        assignment.state = AssignState.UNPROCESSED
        assignment.reason = "命中原话锚点校验未通过，缺锚点不标已指派"
        assignment.reason_code = "REASON_NO_ANCHOR"
        return assignment

    # 路径一致性校验（T22）：楼栋/楼层/科室与原话矛盾 → 标存疑、交人工，不自动指派。
    # 存疑不算 assigned（规则 R1：判不了不猜），保持与金标准评测口径一致。
    consistent, mismatches = check_consistency(text, chosen.code, tree)
    if not consistent:
        assignment.state = AssignState.AMBIGUOUS
        assignment.suspect = True
        assignment.inconsistencies = mismatches
        assignment.reason = "路径不一致存疑交人工：" + "；".join(mismatches)
        assignment.reason_code = "TREE_PATH_INCONSISTENT"
        return assignment

    assignment.code = chosen.code
    assignment.matched_name = chosen.node.name
    assignment.quote_span = chosen.span
    assignment.state = AssignState.ASSIGNED
    assignment.reason = f"命中 {chosen.node.name}({chosen.code})"
    return assignment


def find_space_tree_file(inbox: Path) -> Path | None:
    """在投递目录里找空间资产台账。"""
    preferred = inbox / "space_tree.csv"
    if preferred.exists():
        return preferred
    for candidate in sorted(inbox.glob("*.csv")):
        head = candidate.read_bytes()[:512].decode("utf-8", errors="ignore")
        if "code" in head and "level" in head:
            return candidate
    return None


def find_orders_file(inbox: Path) -> Path | None:
    """在投递目录里找配送单导出表。"""
    for candidate in sorted(inbox.glob("*.xlsx")):
        if candidate.name.startswith("~$"):
            continue
        return candidate
    for candidate in sorted(inbox.glob("*.csv")):
        if candidate.name == "space_tree.csv":
            continue
        raw = candidate.read_bytes()[:512]
        # 表头可能是 GB18030（院内导出常见），UTF-8 解不出来时回退。
        head = raw.decode("utf-8", errors="ignore")
        if "订单" not in head and "订餐" not in head:
            try:
                head = raw.decode("gb18030")
            except UnicodeDecodeError:
                pass
        if "订单" in head or "订餐" in head:
            return candidate
    return None


def run_batch(inbox: str | Path, out_dir: str | Path) -> BatchResult:
    """跑一个批次：读单 → 逐端点判定 → 落指派表。"""
    inbox = Path(inbox)
    out_dir = Path(out_dir)
    if not inbox.is_dir():
        raise FileNotFoundError(f"投递目录不存在：{inbox}")

    space_file = find_space_tree_file(inbox)
    if space_file is None:
        raise FileNotFoundError(f"{inbox} 里没有空间资产台账（space_tree.csv）")
    orders_file = find_orders_file(inbox)
    if orders_file is None:
        raise FileNotFoundError(f"{inbox} 里没有配送单导出表（.xlsx / .csv）")

    tree = load_space_tree_csv(space_file)
    read_result: OrderReadResult = read_orders(orders_file)

    result = BatchResult(
        orders=read_result.orders,
        dirty_rows=read_result.dirty_rows,
        tree=tree,
        tree_version=tree.version,
        encoding=read_result.encoding,
    )
    for order in read_result.orders:
        for endpoint in ("start", "end"):
            result.assignments.append(locate_endpoint(order, endpoint, tree))

    out_dir.mkdir(parents=True, exist_ok=True)
    result.out_dir = str(out_dir)
    write_assignments_csv(result.assignments, out_dir / "assignments.csv", tree)
    return result


def write_assignments_csv(
    assignments: list[Assignment], path: str | Path, tree: SpaceTree | None = None
) -> Path:
    """落指派表 csv（每行一条端点判定，可逐行点回原话与原行）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def render_codes(codes: list[str]) -> str:
        if not codes:
            return ""
        if tree is None:
            return "|".join(codes)
        parts = []
        for code in codes:
            node = tree.nodes.get(code)
            parts.append(f"{code}·{node.name}" if node else code)
        return "|".join(parts)

    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(ASSIGNMENT_COLUMNS)
        for item in assignments:
            span = item.quote_span
            writer.writerow(
                [
                    item.order_no,
                    "起点" if item.endpoint == "start" else "终点",
                    item.source_text,
                    item.code,
                    item.matched_name,
                    span.start if span else "",
                    span.end if span else "",
                    span.text if span else "",
                    render_codes(item.candidates),
                    render_codes(item.excluded_siblings),
                    item.tree_version,
                    item.state.value,
                    item.reason,
                ]
            )
    return path
