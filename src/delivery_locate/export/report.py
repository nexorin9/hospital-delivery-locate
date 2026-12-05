"""报告 md（T40）：jinja2 模板渲染批次概况 + 降级横幅。

给班长与物业看：读了多少单、指派/歧义/未处理各多少、耗时、模型调用次数与失败
次数、错误码分布、别名命中统计。数字必须与导出 csv 行数一致。
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Template

from ..models import AssignState

REPORT_TEMPLATE = """# 院内配送地点指派 · 批次报告

{% if degraded_banner %}
> **降级提示**：{{ degraded_banner }}
{% endif %}

## 批次概况

- 台账版本：{{ tree_version }}
- 读取配送单：{{ order_count }} 单（端点判定 {{ endpoint_count }} 条）
- 已指派：{{ assigned }} · 歧义待确认：{{ ambiguous }} · 未处理：{{ unprocessed }}
- 耗时：{{ elapsed_s }} 秒
- 模型调用：{{ model_calls }} 次（失败 {{ model_failures }} 次）
- 状态：{{ "降级（禁止提交）" if model_degraded else "正常" }}

## 错误码分布

{% if error_codes %}
{% for code, count in error_codes.items() -%}
- `{{ code }}`：{{ count }}
{% endfor %}
{% else %}
- 无错误码
{% endif %}

## 别名命中统计

- 索引别名数：{{ alias_count }}
- 从未命中：{{ never_hit_count }} 条（详见站点指派表旁的别名维护表）
- 高频低置信：{{ low_conf_count }} 条

## 下一步

{% if ambiguous > 0 %}
1. 打开站点指派表，改歧义行并填 `confirmed=true` / 确认人 / 确认时间。
2. 跑 `python -m delivery_locate commit --out <目录>` 生成路线单。
{% else %}
- 本批无歧义行，可直接核对后提交。
{% endif %}
"""


def render_report(stats: dict, degraded_banner: str = "") -> str:
    """用 jinja2 渲染报告 md；默认字段补零，避免模板崩。"""
    defaults = {
        "tree_version": "", "order_count": 0, "endpoint_count": 0,
        "assigned": 0, "ambiguous": 0, "unprocessed": 0, "elapsed_s": 0.0,
        "model_calls": 0, "model_failures": 0, "model_degraded": False,
        "error_codes": {}, "alias_count": 0, "never_hit_count": 0,
        "low_conf_count": 0,
    }
    ctx = {**defaults, **stats, "degraded_banner": degraded_banner}
    return Template(REPORT_TEMPLATE).render(**ctx)


def write_report(stats: dict, path: str | Path, degraded_banner: str = "") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(stats, degraded_banner), encoding="utf-8")
    return path


def stats_from_assignments(assignments, order_count: int, **extra) -> dict:
    """从 Assignment 列表汇总报告数字（与 csv 行数同源）。"""
    counts = {s.value: 0 for s in AssignState}
    for a in assignments:
        counts[a.state.value] += 1
    stats = {
        "order_count": order_count,
        "endpoint_count": len(assignments),
        "assigned": counts[AssignState.ASSIGNED.value],
        "ambiguous": counts[AssignState.AMBIGUOUS.value],
        "unprocessed": counts[AssignState.UNPROCESSED.value],
    }
    stats.update(extra)
    return stats
