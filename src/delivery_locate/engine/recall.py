"""确定性候选召回：候选集不依赖模型，模型只在候选集内排序。

竖切阶段落地三条确定性通道中的前两条（台账标准名精确包含、别名精确包含）
与一条简称前缀通道（院内简称，例如「儿科」→「儿科门诊」/「儿科病区」）。
房间号正则通道与可解释打分分别在后续任务深化，但**候选召回保持确定性**，
这样模型不可达时仍能给出唯一精确命中。

排序规则固定：层级越深越具体 → 命中片段越长越具体 → 位置码字典序，
保证同一批输入的召回结果逐字段可复现。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import QuoteSpan, SpaceNode, SpaceTree
from .locate import find_span, normalize

# 房间号正则通道（T20）：3-12 / 312 房；房间号别名形如 312。
_ROOM_PATTERN = re.compile(r"(?:\d{1,2}[-—]\d{1,3}|\d{2,4})\s*房?")

#: 候选集上限（T20）：超过时按「层级更深 + 命中通道更多」保留并记截断。
CANDIDATE_LIMIT = 20


@dataclass
class RecallResult:
    """召回结果与可核对的通道明细。"""

    candidates: list[Candidate] = field(default_factory=list)
    truncated: list[str] = field(default_factory=list)
    channel_hits: dict[str, list[str]] = field(default_factory=dict)

#: 简称前缀通道的最小长度：太短的描述（如「三」）匹配面太宽，不参与召回。
MIN_PREFIX_LEN = 2


@dataclass(frozen=True)
class Candidate:
    """一个候选：位置码 + 命中通道 + 原文锚点。"""

    code: str
    node: SpaceNode
    channel: str
    span: QuoteSpan

    @property
    def depth(self) -> int:
        return self.node.level.depth


def _match_tokens(node: SpaceNode) -> list[tuple[str, str]]:
    """返回 ``(通道名, 匹配词)`` 列表：标准名在前，别名在后。"""
    tokens: list[tuple[str, str]] = [("exact_name", node.name)]
    for alias in node.aliases:
        if alias:
            tokens.append(("alias", alias))
    return tokens


def recall(text: str, tree: SpaceTree) -> list[Candidate]:
    """对一段地址原话做确定性候选召回。

    返回按「层级更深 → 命中更长 → 位置码字典序」排序的候选列表；同一位置码
    被多条通道命中时只保留最靠前的一条（标准名优先于别名）。
    """
    if not text or not text.strip():
        return []
    norm_text = normalize(text)
    found: dict[str, Candidate] = {}
    for node in tree.active_nodes():
        for channel, token in _match_tokens(node):
            norm_token = normalize(token)
            if not norm_token:
                continue
            if norm_token in norm_text:
                span = find_span(text, token)
                if span is None:
                    continue
                _keep(found, Candidate(node.code, node, channel, span))
                break
            # 简称通道：原话是标准名的前缀（「儿科」→「儿科门诊」）。
            if channel == "exact_name" and len(norm_text) >= MIN_PREFIX_LEN:
                if norm_token.startswith(norm_text):
                    span = find_span(text, text)
                    if span is not None:
                        _keep(found, Candidate(node.code, node, "name_prefix", span))
                        break
    return sorted(
        found.values(),
        key=lambda c: (-c.depth, -len(c.span.text), c.code),
    )


def _keep(found: dict[str, Candidate], candidate: Candidate) -> None:
    """同一位置码只保留一条候选；已有记录优先保留（标准名通道先于别名通道）。"""
    found.setdefault(candidate.code, candidate)


def deepest_level(candidates: list[Candidate]) -> int | None:
    """候选集中最深的层级深度；候选为空返回 ``None``。"""
    if not candidates:
        return None
    return max(c.depth for c in candidates)


def candidates_at_depth(candidates: list[Candidate], depth: int) -> list[Candidate]:
    """取出指定层级的候选。"""
    return [c for c in candidates if c.depth == depth]


def excluded_siblings(tree: SpaceTree, code: str) -> list[str]:
    """被排除的同层兄弟节点（与目标同父、在册）。

    这一列回答调度员最常问的那句「为什么不是它」：同一个科室楼下的其他
    在册位置，即使地址里没提到，也在表里留着。
    """
    node = tree.nodes.get(code)
    if node is None or not node.parent_code:
        return []
    out = []
    for sibling in tree.children(node.parent_code):
        if sibling.code == code:
            continue
        if sibling.status != "active":
            continue
        out.append(sibling.code)
    return sorted(out)


def recall_full(text: str, tree: SpaceTree, limit: int = CANDIDATE_LIMIT) -> RecallResult:
    """三条确定性通道合并：标准名/楼层精确匹配 + 别名查 + 房间号正则。

    每条候选带命中通道与原文锚点；超过上限按「层级更深 + 命中通道更多 + code 字典序」
    保留，被截断的记录在 ``truncated`` 里。
    """
    result = RecallResult()
    if not text or not text.strip():
        return result
    base = recall(text, tree)
    found: dict[str, Candidate] = {c.code: c for c in base}
    channel_by_code: dict[str, set[str]] = {c.code: {c.channel} for c in base}

    # 房间号正则通道：抽出的房间号归一化后命中 node.name / aliases。
    for number in _room_number_tokens(text):
        norm_num = normalize(number)
        if not norm_num:
            continue
        for node in tree.active_nodes():
            tokens = [node.name, *node.aliases]
            if not any(normalize(tok) == norm_num for tok in tokens):
                continue
            span = find_span(text, number)
            if span is None:
                continue
            cand = Candidate(node.code, node, "room_regex", span)
            if node.code not in found:
                found[node.code] = cand
            channel_by_code.setdefault(node.code, set()).add("room_regex")

    channel_hits: dict[str, list[str]] = {}
    for code, cand in found.items():
        for channel in channel_by_code.get(code, {cand.channel}):
            channel_hits.setdefault(channel, []).append(code)
    result.channel_hits = {k: sorted(v) for k, v in channel_hits.items()}

    ordered = sorted(
        found.values(),
        key=lambda c: (-c.depth, -len(channel_by_code.get(c.code, {c.channel})),
                       -len(c.span.text), c.code),
    )
    if len(ordered) > limit:
        kept = ordered[:limit]
        result.truncated = [c.code for c in ordered[limit:]]
        result.candidates = kept
    else:
        result.candidates = ordered
    return result


def _room_number_tokens(text: str) -> list[str]:
    """抽出文本里像房间号的片段（含房字或 3-12 形式）。"""
    out: list[str] = []
    for m in _ROOM_PATTERN.finditer(text):
        raw = m.group(0)
        # 电话号码段里的数字不算房间号。
        around = text[max(0, m.start() - 6): m.end() + 6]
        if re.search(r"\d{7,}", around):
            continue
        out.append(raw)
    return out


def unique_exact_hit(text: str, tree: SpaceTree) -> Candidate | None:
    """唯一精确命中判定（降级路径依赖它）：仅一条通道精确命中且候选集大小恒为 1。"""
    result = recall_full(text, tree)
    if len(result.candidates) != 1:
        return None
    cand = result.candidates[0]
    if cand.channel not in {"exact_name", "room_regex"}:
        return None
    return cand
