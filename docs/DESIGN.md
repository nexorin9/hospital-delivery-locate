# 设计落地方案：令牌 → 终端 ANSI / 令牌 → 导出 xlsx

> 令牌真源：`design-system/tokens.json`；语义与禁用场景见 `design-system/MASTER.md`。
> 本文件只讲**同一套令牌怎么落到两个视觉表面上**：终端会话（主）与导出 xlsx（辅）。
>
> **本产品无浏览器界面**：不建 Web 面板、不建常驻 HTTP 服务面。
> 渲染栈是 CLI + 静态表格，终端与表格**共用一份令牌真源**，不各写一套。

---

## 一、令牌 → 终端 ANSI 映射

### 1.1 为什么终端侧用 ANSI 序号而不是 hex

终端只有 16 色（或 256 色），**最终颜色由用户终端主题决定**，写死 hex 在终端里做不到，
写死 ANSI 序号又会让「调色板记录」与「实际渲染」脱节。因此：

- **`tokens.json` 里的 hex 是调色板记录**（评审、xlsx 侧、设计对照都用它）；
- **终端侧固定映射到标准 ANSI 序号**，在任意主题下都不会出现「代码里是深蓝、屏幕上是一片看不见的深蓝」；
- 两者的对应关系由下表锁死，**改一边必须改另一边**，改法是改 `tokens.json` 再重新导出。

### 1.2 语义映射表

| 令牌 | hex（真源） | ANSI SGR | 用在哪 |
|---|---|---|---|
| `--color-text-primary` | `#1F2328` | `39`（默认前景） | 订单号、地址描述 |
| `--color-text-secondary` | `#646A73` | `90` | 命中原话、判定说明、列头辅助字 |
| `--color-text-placeholder` | `#98A2AC` | `2;90` | 空值占位 |
| `--color-text-disabled` | `#98A2AC` | `2;90` | 禁用态 |
| `--color-text-inverse` | `#FFFFFF` | `97`（底 `40`） | 反色块上的文字 |
| `--color-border-hairline` | `#E5E6EB` | `90` | 分隔线、竖线 |
| `--color-border-focus` | `#1A6FD4` | `1;94` | 焦点可见 |
| `--color-primary-base` | `#1A6FD4` | `1;94` | **位置码（终点 > 起点）** |
| `--color-primary-strong` | `#12539E` | `34` | 位置码按下态、强调降级 |
| `--color-success-base` | `#17864B` | `32` | 已指派 |
| `--color-warning-base` | `#B7791F` | `33` | 歧义待确认 |
| `--color-danger-base` | `#C23B33` | `31` | 未处理（不猜） |
| `--color-info-base` | `#175CD3` | `36` | 说明 / 提示 |
| `--color-model-base` | `#7A5AF8` | `35` | 模型参与过的判定 |
| `--color-surface-subtle` | `#F7F8FA` | `100`（底） | 运行摘要块底、表头行底 |
| `--color-surface-sunken` | `#F2F3F5` | `100`（底） | 隔行分组底 |
| `--color-banner-degraded-bg` | `#B54708` | `43`（底）+ `97`（字） | 降级横幅 |

> **降级横幅在终端用 43 底 + 97 字**：白字黄底在明暗两种主题下都可读，
> 且与 `danger`（未处理）用的红字在形状上区分得开——一个是「整条横幅」，一个是「行内标记」。

### 1.3 七态在终端上的等价表达

终端没有指针悬停，因此把 UI 的七态翻译成**行内可辨的呈现方式**：

| UI 态 | 终端等价 | 实现 |
|---|---|---|
| 默认 | 普通行 | `39` |
| 悬停 | 当前焦点项高亮 | `1;94`（等宽对齐的高亮行） |
| 按下 | 提交中的动作行 | `34` + 左侧 `>` 标记 |
| 焦点可见 | 焦点项 | `1;4;94`（加粗 + 下划线，不依赖颜色） |
| 禁用 | 不可执行的分支说明 | `2;90` |
| 加载 | 进度行 | `\r` 覆写 `已处理 n/总数`，**无缓动、无插值** |
| 空 / 错 | 空态文案 / 错态文案 | 空态 `90`；错态 `31` + 稳定错误码 + 处置动作 |

> 焦点态在终端里用**加粗 + 下划线**而不是颜色，颜色留给状态语义——
> 这与「状态不靠颜色单独承载」是同一条纪律。

### 1.4 终端单行版式（信息层级）

```text
YC-20261119-0137  起 营养科(DEPT-NUTR)  止 312房(ROOM-SURG-2-312)  命中「312 房」
```

- **一屏一个主角 = 一行一单**；单行不折行（≤120 / 160 列两档）。
- 单行内视觉权重顺序：**终点位置码 > 起点位置码 > 命中原话 > 状态标记**。
- 命中原话用次要色但**不截断**（原话是证据，截断等于毁掉证据）。
- 状态同时给**文字**（`已指派` / `歧义待确认` / `未处理` / `降级`）与**颜色**，不靠颜色单独区分。

---

## 二、令牌 → 导出 xlsx 样式映射

导出 xlsx 由 `openpyxl` 生成，**样式参数全部从 `tokens.json` 的 `xlsx` 段与 `color` 段取**，
代码里不写裸色值与裸字号。

### 2.1 元素级映射

| 导出元素 | 令牌 | 取值 | 说明 |
|---|---|---|---|
| 表头填充 | `xlsx.headerFill` | `#F7F8FA` | 不铺主色 |
| 表头字体色 | `xlsx.headerFontColor` | `#1F2328` | — |
| 表头字号 | `xlsx.headerFontSizePt` | `9 pt` | 12px |
| 表头加粗 | `xlsx.headerBold` | `true` | — |
| 表头行高 | `xlsx.headerHeightPt` | `27 pt` | 36px |
| 数据行底 | `color.surface.base` | `#FFFFFF` | — |
| 交替行底 | `color.surface.sunken` | `#F2F3F5` | 超过一屏才隔行，避免密表花 |
| 正文字体色 | `xlsx.bodyFontColor` | `#1F2328` | — |
| 正文字号 | `xlsx.bodyFontSizePt` | `10 pt` | 13px |
| 正文字体 | `xlsx.bodyFontName` | `微软雅黑` | 中文列 |
| 等宽字体 | `xlsx.monoFontName` | `Consolas` | 位置码 / 订单号 / 幂等键 / 置信度列 |
| 等宽字号 | `xlsx.monoFontSizePt` | `10 pt` | 与正文同号，只换字族 |
| 数据行高 | `xlsx.rowHeightPt` | `24 pt` | 32px（紧凑档） |
| 边框色 | `xlsx.borderColor` | `#E5E6EB` | hairline |
| 边框宽 | `xlsx.borderWidth` | `1` | — |
| 数值列对齐 | `xlsx.numericAlign` | `right` | 置信度、候选数 |
| 文本列对齐 | `xlsx.textAlign` | `left` | 其余列 |
| 置信度格式 | `xlsx.confidenceFormat` | `0.00` | 定点小数，便于逐行比差异 |
| 计数格式 | `xlsx.numericFormat` | `0` | 候选数、兄弟节点数 |

### 2.2 列宽与列族

| 列 | 宽度令牌 | 列族 | 样式要点 |
|---|---|---|---|
| 订单号 | `xlsx.orderNoColumnWidth`（18） | 等宽 | 等宽字体、右对齐 |
| 起点描述 / 终点描述 | 文本 | 无衬线 | 左侧 |
| 起点位置码 / 终点位置码 | `xlsx.codeColumnWidth`（20） | 等宽 | 等宽字体、右对齐 |
| **命中原话** | `xlsx.quoteColumnWidth`（42） | 无衬线 | **固定宽度、不自动收缩**（证据是立身之本） |
| 候选集版本 | 文本 | 无衬线 | — |
| 状态 | `xlsx.statusColumnWidth`（14） | 语义 | 见 2.3 |
| 置信 | `xlsx.confidenceColumnWidth`（10） | 等宽 | 右对齐、`0.00` |
| 被排除兄弟节点 / 排除理由 | 文本 | 无衬线 | 歧义行才填，已指派行留空 |
| 人工确认 / 确认人 / 确认时间 | 文本 | 无衬线 | 供调度员在表上直接改 |

### 2.3 状态的双重承载

xlsx 没有「徽章」控件，状态用**文字 + 字体色**同时表达：

| 状态 | 文字 | 字体色令牌 | 取值 |
|---|---|---|---|
| 已指派 | `已指派` | `color.success.ink` | `#0F6B3A` |
| 歧义待确认 | `歧义待确认` | `color.warning.ink` | `#8A5A10` |
| 未处理 | `未处理` | `color.danger.ink` | `#A82B24` |
| 降级 | `降级` | `color.banner.degradedBg` | `#B54708` |

> 填**文字**的是 `ink` 档，不是 `base` 档：`warning` 的 base `#B7791F` 在白底只有 3.64:1，
> 达不到正文 4.5:1。详见 `design-system/MASTER.md` 第二节。

### 2.4 表格结构约定

| 约定 | 取法 | 依据 |
|---|---|---|
| 粘性表头 | 冻结首行（`freeze_panes = "A2"`） | 基线「表头粘性固定」 |
| 分页 | 超过 `size.tablePageSize`（200）行自动分页签，每页重复表头 | 基线「超过 200 行必须分页」 |
| 等宽数字 | xlsx 无 `tabular-nums`，用**等宽字体 + 右对齐 + 定点数字格式**等效实现 | 基线「数值列右对齐 + tabular-nums」 |
| 空态 | 首行给「本批没有待指派的配送单（inbox 为空）」+ 下一步动作，不用空白页 | 基线「空态给文案与下一步动作」 |
| 错态 | 首行给「候选集取数不完整，已拒绝跑批：<原因>」+ 稳定错误码 | 本产品安全侧：失败不静默改数据 |

---

## 三、令牌加载约定（供 Task 3 的 `export/theme.py` 使用）

```python
# 唯一真源：design-system/tokens.json
# 加载方式：递归遍历，把每个带 "$value" 的叶子折成扁平字典，键为路径点号连接。
# 例：{"color": {"primary": {"base": {"$value": "#1A6FD4"}}}} → "color.primary.base" = "#1A6FD4"
```

| 用途 | 取哪一段 | 给谁 |
|---|---|---|
| 终端 ANSI | `color.*` + 本文件 1.2 的映射表 | `export/theme.py` 的终端主题 |
| 导出 xlsx | `xlsx.*` + `color.*` | `export/theme.py` 的表格样式 |
| 字号 / 间距 / 圆角 | `text.*` / `space.*` / `radius.*` | 报告 md 与未来 HTML 预览 |

**加载失败时必须显式报错**，不得回落到硬编码默认值——静默回落会让「统一改色」失效，
这正是令牌层要解决的问题。

---

## 四、机检

```bash
python3 cf_ui_ref.py --audit hospital-delivery-locate   # 须 0 error
```

检查项覆盖：令牌文件存在、无裸色值（>20 处报错 / >5 处警告）、无 emoji 当图标、
有焦点可见样式、有 `prefers-reduced-motion` 降级块、无 `px` 字号、表格有 `tabular-nums`。
