# 架构、状态机与审计链

本文是 `README.md` 架构小节的技术展开：`src/delivery_locate/models.py` 是内部结构真源，本文只说明模块边界与不变量。

## 1. 模块边界

| 层 | 模块 | 输入 → 输出 | 不变量 |
|----|------|-------------|--------|
| 配置 | `config.py` | 环境变量 / `.env` → `Config` | 环境变量优先；`redacted()` 是唯一日志出口 |
| 取数 | `ingest/space_{api,sql,file}.py` | 院内资产 → 同一 `SpaceTree` | 三路 conformance，字段改名显式报错 |
| 取数 | `ingest/orders_{file,api}.py` | xlsx / GB18030 csv / 接口 → `DeliveryOrder[]` | 列名从表头读，合并单元格保留全部物理行号 |
| 建树 | `tree/builder.py` | 资产行 → 五层树 + 冲突表 | 父码可乱序；同层同名冲突子树降级 |
| 索引 | `tree/alias_index.py` | 别名 + 台账版本 → 受控候选 | 一别名多码不覆盖；别名随版本走 |
| 判定 | `engine/` | 端点原文 → `Assignment` | 候选 ID 受限；原话锚点必须逐字符回指 |
| 网关 | `llm/gateway.py` | 候选集 + 提示 → 结构化选择 | 单一 OpenAI-compatible 协议；重试 ≤2；降级禁止提交 |
| 导出 | `export/` | `Assignment[]` → xlsx / csv / json / md | 状态文字 + 语义色双重承载；样式取自令牌 |
| 写回 | `writeback/` | 确认行 → 调度系统路线单 | 只带位置码；幂等键；确认闸门 |

## 2. 空间树与消歧

五层固定顺序：`campus → building → floor → department → room`。跨系统权威标识只有 `code`，`name` 只作展示。同名不同码靠 `parent_code` 全链消歧：

```text
CAMPUS-MAIN
└── BUILDING-OUTPATIENT
    └── FLR-OP-2
        └── DEPT-PED-CLINIC（儿科门诊）
CAMPUS-MAIN
└── BUILDING-INPATIENT
    └── FLR-IP-4
        └── DEPT-PED-WARD（儿科病区）
```

构造期做四件事：父码乱序拓扑排序、孤儿节点标记、环状引用断开、同层同名冲突子树降级为 `blocked_by_conflict`。`active_nodes()` 过滤冲突与孤儿，受控候选集只从活跃节点召回。

## 3. 判定链

```text
端点原文
  → extract_terms()        术语 + 字符偏移
  → recall_full()          标准名 / 别名 / 房间号三通道
  → check_consistency()    楼栋 / 楼层 / 院区与术语交叉校验
  → score_candidate()      路径一致性加权打分 + 兄弟惩罚
  → decide_from_ids()      受限候选集内唯一选择
  → verify()               结构 / 字典映射 / 业务一致性三层
  → QuoteSpan 回指校验     text[start:end] == text
  → Assignment
```

`decide_from_ids()` 不接受自由文本位置码：空候选或越界 ID 一律 `unprocessed`，同层多解或路径矛盾一律 `ambiguous`。模型不可达时走确定性规则 + 一致性校验，四指标仍达阈值，但整批标记降级态并禁止 `commit`。

## 4. 六态状态机

唯一合法迁移表在 `models.py:ALLOWED_TRANSITIONS`，非法迁移抛 `STATE_TRANSITION_ILLEGAL`：

| 从 | 允许到 |
|----|--------|
| `assigned` | `confirmed` / `pending_writeback` |
| `ambiguous` | `confirmed` / `pending_writeback` |
| `unprocessed` | `assigned` / `pending_writeback` |
| `confirmed` | `written_back` / `pending_writeback` |
| `pending_writeback` | `written_back` |
| `written_back` | 无（终态） |

```text
  assigned ─┐
  ambiguous ┼─▶ confirmed ─▶ written_back
  unprocessed ┘      │              ▲
                     └──▶ pending_writeback ─┘
```

`commit` 硬闸门：`confirmed=true` 且 `confirmed_by` / `confirmed_at` 齐全才进入写回；降级态直接拒绝（退出码 3）。

## 5. 幂等与并发重放

- 键：`Idempotency-Key = sha256(order_no|start_code|end_code)`，写入 sqlite 台账 `writeback` 表唯一索引。
- 台账命中：零请求复用既有 `route_no`，不重复建单。
- 409：视为成功，复用响应里的回执号，错误码 `WB_CONFLICT_409`。
- 422 / 5xx / 超时：转 `pending_writeback`，不丢单、不猜测成功，错误码 `WB_VERSION_422` / `WB_RETRY_EXHAUSTED`。
- `rebuild_from_audit()` 可从 `审计.json` 重建台账，应对台账文件丢失。

请求体只含位置码与原话锚点；`assert_no_name()` 拦截 `*_name` 字段与位置码字段里的中文名串，确保名称歧义不进业务系统。

## 6. 审计链

每条判定落四个可机器核对的字段：

| 字段 | 用途 |
|------|------|
| `quote_span.start` / `end` | 原话在原始单元格中的字符偏移 |
| `quote_span.text` | 原文子串，必须满足 `text[start:end] == text` |
| `tree_version` | 判定时使用的空间资产台账版本 |
| `reason_code` / `score_details` | 拒答原因与打分分量，供复核 |

`审计.json` 汇总全字段齐全率、回指校验率、错误码分布；`report.md` 把同一批计数翻成调度员看得懂的下一步动作。事后追溯靠 `审计.json` + `run-summary.json` + 台账三件套闭环。

## 7. 可观测性与降级

每行日志是一条 JSON，凭据字段在写日志前脱敏，错误码必须属于 `observability.VALID_CODES`。`run-summary.json` 记录批大小、耗时、四指标、降级态与错误码分布。模型重试上限 2 次（指数退避），超过即降级：唯一精确命中保留，其余未处理，禁止提交。
