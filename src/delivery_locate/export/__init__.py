"""导出包：终端与导出表格两个视觉表面共用的渲染层。

分层：

* ``theme`` —— 令牌真源（``design-system/tokens.json``）→ 终端 ANSI 主题 +
  导出 xlsx 样式规格；**唯一真源**，两侧不漂移。
* ``messages`` —— 文案真源（空态 / 错态 / 降级 / 拒答），终端与表格共用一份。
* ``skeleton`` —— 站点指派表的**灰度骨架**（假数据渲染），把版式与样式先定死。
"""

from __future__ import annotations

from . import messages, skeleton, theme

__all__ = ["messages", "skeleton", "theme"]
