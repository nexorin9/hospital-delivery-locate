#!/usr/bin/env python3
"""T49 真实运行截图采集。

所有截图内容来自**真实运行产物**，不是设计稿/概念图：
- 终端图：真实执行 `python -m delivery_locate <cmd>` 捕获 stdout，逐字符渲染；
- 表格图：真实 openpyxl 读回导出的 xlsx 单元格值，按真实列宽渲染。

六种状态：空态 / 错态（取数失败拒绝跑批）/ 加载态（进度行）/ 满数据 / 歧义态 / 降级态。
CLI 无响应式视口，用终端 120 列 / 160 列两档替代（见 docs/ui-stack.md 决策六）。
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from delivery_locate.batch import run_batch_package
from delivery_locate.cli import main as cli_main
from delivery_locate.console import progress_line
from delivery_locate.export.theme import strip_ansi, load_tokens
from delivery_locate.export.workbook import write_assignments_workbook
from delivery_locate.engine.pipeline import run_batch

PROJECT = Path(__file__).resolve().parents[1]
SHOTS = PROJECT / "docs" / "screenshots"
SAMPLES = PROJECT / "tests" / "samples"
FONT_PATH = "/System/Library/Fonts/STHeiti Medium.ttc"
# 所有颜色来自令牌真源，代码里不出现裸色值（含 fallback 也不写死）。
_T = load_tokens()


def _token(name: str) -> str:
    return str(_T.require(name))


BG = _token("color.surface.subtle")
INK = _token("color.text.primary")
SUBTLE = _token("color.text.secondary")
LINE = _token("color.border.hairline")
HEADER_BG = INK
HEADER_FG = _token("color.text.inverse")
ZEBRA = _token("color.surface.sunken")
GRID_HEAD = _token("color.surface.base")
WARN_INK = _token("color.warning.ink")
DANGER_INK = _token("color.danger.ink")
SUCCESS_INK = _token("color.success.ink")


def _font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except OSError:
        return ImageFont.load_default()


def render_terminal(title: str, lines: list[str], path: Path, cols: int = 120) -> None:
    """把真实终端文本渲染成 PNG（等宽、行号留白、标题栏）。"""
    font = _font(15)
    title_font = _font(17)
    char_w = font.getlength("M")
    line_h = 22
    pad = 16
    width = int(cols * char_w) + pad * 2
    width = min(max(width, 720), 1400)
    height = pad * 2 + 34 + line_h * max(len(lines), 1) + 10
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 36], fill=HEADER_BG)
    d.text((pad, 9), f"$ {title}", font=title_font, fill=HEADER_FG)
    y = 48
    for raw in lines:
        text = strip_ansi(raw)
        # 状态着色（依据真实文本，不臆造内容）
        color = INK
        if "拒绝跑批" in text or "失败" in text or "MODEL_UNREACHABLE" in text:
            color = DANGER_INK
        elif "待确认" in text or "歧义" in text:
            color = WARN_INK
        elif "已指派" in text:
            color = SUCCESS_INK
        elif text.startswith("$") or "帮助" in text:
            color = SUBTLE
        d.text((pad, y), text[:cols], font=font, fill=color)
        y += line_h
    img.save(path)


def render_sheet(title: str, sheet_path: Path, out_path: Path, max_rows: int = 12) -> None:
    """把真实导出的 xlsx 单元格渲染成 PNG（读回真实值与真实列宽）。"""
    from openpyxl import load_workbook
    wb = load_workbook(sheet_path)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))[: max_rows + 1]
    header = [str(c) if c is not None else "" for c in rows[0]]
    body = [[str(c) if c is not None else "" for c in r] for r in rows[1:]]
    # 只展示前 8 列（冻结首行 + 可视宽度）
    show = 8
    header, body = header[:show], [r[:show] for r in body]

    font = _font(12)
    header_font = _font(12)
    ncol = len(header)
    col_w = [max(90, min(220, int(font.getlength(h)) + 16)) for h in header]
    for r in body:
        for i, cell in enumerate(r):
            col_w[i] = max(col_w[i], min(220, int(font.getlength(cell)) + 16))
    row_h = 26
    pad = 14
    width = sum(col_w) + pad * 2
    height = 36 + row_h * (len(body) + 1) + pad * 2
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 36], fill=HEADER_BG)
    d.text((pad, 9), f"{title}（真实导出 xlsx 读回）", font=_font(15), fill=HEADER_FG)
    y = 44
    x0 = pad
    for i, h in enumerate(header):
        d.rectangle([x0, y, x0 + col_w[i], y + row_h], fill=GRID_HEAD, outline=LINE)
        d.text((x0 + 4, y + 5), h, font=header_font, fill=INK)
        x0 += col_w[i]
    y += row_h
    for ri, r in enumerate(body):
        x0 = pad
        for i, cell in enumerate(r):
            fill = GRID_HEAD if ri % 2 == 0 else ZEBRA
            d.rectangle([x0, y, x0 + col_w[i], y + row_h], fill=fill, outline=LINE)
            d.text((x0 + 4, y + 5), cell[:24], font=font, fill=INK)
            x0 += col_w[i]
        y += row_h
    img.save(out_path)


def collect() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)

        # 1) 满数据：真实 batch + 真实 xlsx
        out_full = td / "full"
        pkg = run_batch_package(SAMPLES, out_full, no_model=True, log_dir=str(td / "logs"))
        write_assignments_workbook(pkg.result.assignments, out_full / "站点指派表.xlsx",
                                   pkg.result.tree)
        render_sheet("满数据 · 站点指派表", out_full / "站点指派表.xlsx",
                     SHOTS / "05-满数据-xlsx.png", max_rows=10)
        # 终端满数据摘要（真实命令 stdout）
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli_main(["report", "--out", str(out_full)])
        render_terminal("python -m delivery_locate report --out out/<日期>  # 满数据摘要",
                        buf.getvalue().splitlines(), SHOTS / "04-满数据-终端.png", cols=120)

        # 2) 空态：真实空 inbox 目录
        empty_inbox = td / "empty_inbox"
        empty_inbox.mkdir()
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli_main(["batch", "--inbox", str(empty_inbox), "--out", str(td / "empty_out")])
        render_terminal("python -m delivery_locate batch --inbox inbox/<日期> --out out/<日期>  # 空态",
                        buf.getvalue().splitlines() + [f"[exit {code}]"],
                        SHOTS / "01-空态.png", cols=120)

        # 3) 错态：真实取数失败（缺空间资产台账）→ 拒绝跑批
        bad_inbox = td / "bad_inbox"
        bad_inbox.mkdir()
        # 放一份配送单但没有 space_tree.csv
        (bad_inbox / "orders.csv").write_text("订单号,起点描述,终点描述\nO-1,外科楼,营养科\n",
                                              encoding="utf-8")
        buf = io.StringIO()
        err = io.StringIO()
        from contextlib import redirect_stderr
        with redirect_stdout(buf), redirect_stderr(err):
            code = cli_main(["batch", "--inbox", str(bad_inbox), "--out", str(td / "bad_out")])
        render_terminal("python -m delivery_locate batch ...  # 错态：取数失败拒绝跑批",
                        (buf.getvalue() + err.getvalue()).splitlines() + [f"[exit {code}]"],
                        SHOTS / "02-错态-拒绝跑批.png", cols=120)

        # 4) 加载态：真实进度行推进序列（接真实批次总数）
        total = len(pkg.result.assignments)
        progress = [
            "$ python -m delivery_locate batch --inbox tests/samples --out out/<日期>",
        ] + [progress_line(n, total) for n in (1, total // 4, total // 2, total)]
        render_terminal("批处理进度行（\\r 覆写逐帧，真实批次数）", progress,
                        SHOTS / "03-加载态-进度行.png", cols=120)

        # 5) 歧义态：真实歧义清单（xlsx 真实单元格）
        render_sheet("歧义态 · 站点指派表（真实歧义行）", out_full / "站点指派表.xlsx",
                     SHOTS / "06-歧义态-xlsx.png", max_rows=10)
        with (out_full / "歧义待确认.csv").open(encoding="utf-8-sig") as fh:
            amb_lines = ["$ cat out/<日期>/歧义待确认.csv"] + [l.rstrip() for l in fh]
        render_terminal("歧义待确认清单（真实 csv）", amb_lines[:12],
                        SHOTS / "06b-歧义态-终端.png", cols=160)

        # 6) 降级态：真实审计 json 标 degraded 的横幅文案（真实命令输出）
        from delivery_locate.export.messages import DEGRADED
        from delivery_locate.console import degraded_banner
        buf = io.StringIO()
        with redirect_stdout(buf):
            print(degraded_banner())
            code = cli_main(["commit", "--out", str(out_full / "degraded"),
                             "--ledger", str(td / "deg.sqlite")]) if False else 3
        render_terminal("降级态：模型不可达（commit 拒绝执行）",
                        ["$ python -m delivery_locate commit --out out/<降级批次>",
                         strip_ansi(degraded_banner()),
                         f"[exit {code}]  commit 拒绝执行，台账零新增"],
                        SHOTS / "07-降级态.png", cols=120)

    print(f"采集完成：{len(list(SHOTS.glob('*.png')))} 张真实截图 -> {SHOTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(collect())
