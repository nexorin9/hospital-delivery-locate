"""终端骨架：CLI 的单行版式、进度行与运行摘要（batch / commit / report / eval）。

**本任务只搭骨架，不接业务逻辑**：先把调度员每天要看的终端表面定死 ——
一行一单的版式、进度行的刷新方式、四个子命令的运行摘要版式、空态与错态文案，
后续任务（真实跑批、写回、复看、评测）把真数字接进来即可。

样式全部取自 ``design-system/tokens.json``（终端 ANSI 侧），文案取自
``export/messages.py``（终端与导出表格共用一份）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .export import messages
from .export.theme import TerminalTheme, display_width, pad_to

#: 子命令清单（骨架阶段四个子命令都有版式）。
COMMANDS = ("batch", "commit", "report", "eval")


@dataclass(frozen=True)
class Segment:
    """摘要行里的一段文字 + 语义色。"""

    text: str
    semantic: str = "text"


def progress_line(done: int, total: int) -> str:
    """进度行：``已处理 n/总数``。

    终端里只有一种「动」：``\\r`` 覆写同一行的状态刷新，**无缓动、无插值**
    （见 docs/DESIGN.md §1.3 与 docs/ui-stack.md 决策四）。
    """
    return f"已处理 {done}/{total}"


def order_line(
    *,
    order_no: str,
    start_name: str,
    start_code: str,
    end_name: str,
    end_code: str,
    quote: str,
    state: str,
) -> str:
    """一行一单的主界面行。

    单行内视觉权重顺序：**终点位置码 > 起点位置码 > 命中原话 > 状态标记**
    （docs/DESIGN.md §1.4）。命中原话用次要色但**不截断** —— 截断等于毁掉证据。
    """
    parts = [
        theme().render_semantic("text", order_no),
        f"{theme().render_semantic('secondary', '起')} "
        f"{theme().render_semantic('text', start_name)}({theme().render_code(start_code)})",
        f"{theme().render_semantic('secondary', '止')} "
        f"{theme().render_semantic('text', end_name)}({theme().render_code(end_code)})",
        f"{theme().render_semantic('secondary', '命中')}{theme().render_quote(f'「{quote}」')}",
        theme().render_state_label(state),
    ]
    return "  ".join(parts)


def summary_block(title: str, rows: Sequence[tuple[str, Sequence[Segment]]]) -> list[str]:
    """运行摘要块：整块用 surface.subtle 底，标签次要色，值正文色。

    标签按最宽标签对齐（按**显示宽度**算，中文占两列），值可分多段带语义色。
    """
    label_width = max((display_width(label) for label, _ in rows), default=0)
    lines = [theme().render_block_line([theme_title(title)])]
    for label, segments in rows:
        rendered = [theme_segment(seg.semantic, seg.text) for seg in segments]
        padded = f"{pad_to(label, label_width)}  "
        lines.append(theme().render_block_line([theme().render_semantic("secondary", padded), *rendered]))
    return lines


def theme_title(title: str) -> str:
    """摘要块标题：主色。"""
    return theme().render_semantic("primary", title)


def theme_segment(semantic: str, text: str) -> str:
    """摘要段：按语义色渲染。"""
    return theme().render_semantic(semantic, text)


def empty_state(text: str = messages.EMPTY_INBOX) -> list[str]:
    """空态：说明 + 下一步动作（不写「No data」）。"""
    return [
        theme().render("empty", text),
        theme().render_semantic("secondary", f"下一步：{messages.EMPTY_NEXT_ACTION}"),
    ]


def error_state(text: str, error_code: str) -> list[str]:
    """错态：说明 + 稳定错误码 + 处置动作。"""
    return [
        theme().render("error", text),
        theme().render_semantic("secondary", f"错误码：{error_code}"),
        theme().render_semantic("secondary", f"下一步：{messages.ERROR_NEXT_ACTION}"),
    ]


def degraded_banner(text: str = messages.DEGRADED) -> str:
    """降级横幅：深底反色字，写明原因与影响范围。"""
    return theme().render_banner(f" {text} ")


# --------------------------------------------------------------------------
# 四个子命令的摘要版式（骨架阶段用假数字）
# --------------------------------------------------------------------------


def batch_skeleton(
    *,
    inbox: str = "inbox/2026-11-19-早班",
    out_dir: str = "out/2026-11-19-早班",
    tree_version: str = "SP-2026-11-19",
    order_count: int = 60,
    dirty_rows: int = 2,
    encoding: str = "GB18030",
    assigned: int = 104,
    ambiguous: int = 10,
    unprocessed: int = 6,
    elapsed_seconds: float = 4.8,
    model_calls: int = 118,
    model_failures: int = 0,
    artifact: str = "assignments.csv",
    artifact_rows: int = 120,
) -> list[str]:
    """``batch`` 的运行摘要版式。"""
    return summary_block(
        f"批次 · 台账版本 {tree_version}",
        [
            ("投递目录", [Segment(inbox)]),
            (
                "读取配送单",
                [
                    Segment(f"{order_count} 单", "text"),
                    Segment(f"（脏行 {dirty_rows} 条已记未处理）", "secondary"),
                    Segment(f" · 编码 {encoding}", "secondary"),
                ],
            ),
            (
                "端点判定",
                [
                    Segment(f"{artifact_rows} 个：", "text"),
                    Segment(f"已指派 {assigned}", "success"),
                    Segment(" · ", "secondary"),
                    Segment(f"歧义待确认 {ambiguous}", "warning"),
                    Segment(" · ", "secondary"),
                    Segment(f"未处理 {unprocessed}", "danger"),
                ],
            ),
            (
                "耗时",
                [
                    Segment(f"{elapsed_seconds} 秒", "text"),
                    Segment(" · ", "secondary"),
                    Segment("模型调用 ", "secondary"),
                    Segment(f"{model_calls} 次", "text"),
                    Segment(f"（失败 {model_failures} 次）", "secondary"),
                ],
            ),
            (
                "产物",
                [
                    Segment(f"{out_dir}/{artifact}", "text"),
                    Segment(f"（{artifact_rows} 行判定）", "secondary"),
                ],
            ),
        ],
    )


def commit_skeleton(
    *,
    out_dir: str = "out/2026-11-19-早班",
    total_rows: int = 120,
    written: int = 112,
    idempotent_hit: int = 0,
    skipped_unconfirmed: int = 8,
    pending: int = 0,
    elapsed_seconds: float = 2.1,
) -> list[str]:
    """``commit`` 的运行摘要版式（写回闸门）。"""
    return summary_block(
        "提交 · 写回配送调度系统",
        [
            ("导出包", [Segment(out_dir)]),
            (
                "判定行",
                [
                    Segment(f"{total_rows} 行", "text"),
                    Segment(" · ", "secondary"),
                    Segment(f"已写回 {written}", "success"),
                    Segment(" · ", "secondary"),
                    Segment(f"命中幂等 {idempotent_hit}", "info"),
                ],
            ),
            (
                "未写回",
                [
                    Segment(f"未确认跳过 {skipped_unconfirmed}", "warning"),
                    Segment(" · ", "secondary"),
                    Segment(f"待重放 {pending}", "danger"),
                ],
            ),
            ("耗时", [Segment(f"{elapsed_seconds} 秒", "text")]),
        ],
    )


def report_skeleton(
    *,
    out_dir: str = "out/2026-11-19-早班",
    order_count: int = 60,
    assigned: int = 104,
    ambiguous: int = 10,
    unprocessed: int = 6,
    degraded: bool = False,
) -> list[str]:
    """``report`` 的运行摘要版式（复看批次，不重跑、不写回）。"""
    rows = [
        ("批次", [Segment(out_dir)]),
        ("配送单", [Segment(f"{order_count} 单", "text")]),
        (
            "端点判定",
            [
                Segment(f"已指派 {assigned}", "success"),
                Segment(" · ", "secondary"),
                Segment(f"歧义待确认 {ambiguous}", "warning"),
                Segment(" · ", "secondary"),
                Segment(f"未处理 {unprocessed}", "danger"),
            ],
        ),
    ]
    if degraded:
        rows.append(("批次状态", [Segment("降级", "danger"), Segment("（模型不可达）", "secondary")]))
    return summary_block("批次概况 · 只读复看", rows)


def eval_skeleton(
    *,
    gold_path: str = "tests/gold/",
    pred_path: str = "out/2026-11-19-早班/assignments.csv",
    precision: float = 0.94,
    recall: float = 0.91,
    ambiguity_reject_rate: float = 0.96,
    unprocessed_rate: float = 0.04,
) -> list[str]:
    """``eval`` 的运行摘要版式（四个指标）。"""
    return summary_block(
        "评测 · 金标准对拍",
        [
            ("金标准", [Segment(gold_path)]),
            ("判定结果", [Segment(pred_path)]),
            (
                "精度",
                [
                    Segment(f"precision {precision:.2f}", "success"),
                    Segment(" · ", "secondary"),
                    Segment(f"recall {recall:.2f}", "success"),
                ],
            ),
            (
                "拒答与未处理",
                [
                    Segment(f"歧义拒答率 {ambiguity_reject_rate:.2f}", "info"),
                    Segment(" · ", "secondary"),
                    Segment(f"未处理率 {unprocessed_rate:.2f}", "warning"),
                ],
            ),
        ],
    )


#: 主题懒加载：令牌真源缺失时**在用到的时刻**显式报错，而不是等到跑批才炸；
#: 也不在 import 时就失败（离院离线部署时令牌目录可能还没指好）。
_THEME: TerminalTheme | None = None


def theme() -> TerminalTheme:
    """取终端主题（懒加载 + 缓存）。"""
    global _THEME
    if _THEME is None:
        _THEME = TerminalTheme()
    return _THEME
