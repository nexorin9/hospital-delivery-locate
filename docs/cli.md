# CLI 完整参考

四个子命令：`batch` / `commit` / `report` / `eval`。入口 `python -m delivery_locate`。

## 子命令表

| 子命令 | 用途 | 关键参数 |
|--------|------|----------|
| `batch` | 读投递目录 → 判定 → 出导出包四件套 + 报告/别名表/运行摘要 | `--inbox` `--out` `--space-source` `--shift` `--no-model` |
| `commit` | 只提交人工确认行 → 写回配送调度系统 | `--out` `--ledger` `--allow-degraded` |
| `report` | 复看某批概况（不跑批、不写回） | `--out` `--json` |
| `eval` | 在金标准上复算四指标并更新 `reports/gold-matrix.json` | `--gold` `--pred` `--out` |

## `batch` 参数

| 参数 | 默认 | 说明 |
|------|------|------|
| `--inbox` | 必填 | 投递目录，放配送单导出表与空间资产台账 `space_tree.csv` |
| `--out` | 必填 | 产物目录 |
| `--space-source` | `file` | 空间资产取数路：`file` / `api` / `sql`；后两者需配环境变量 |
| `--shift` | `AM` | 班次 |
| `--no-model` | 否 | 不调模型，走确定性规则 + 路径一致性校验（院内离线可用） |

## `commit` 参数

| 参数 | 默认 | 说明 |
|------|------|------|
| `--out` | 必填 | 批次产物目录（读其中的 `审计.json`） |
| `--ledger` | `.state/writeback_ledger.sqlite` | 跨批次幂等台账 |
| `--allow-degraded` | 否 | 显式允许降级态提交；默认拒绝 |

## 退出码表

| 退出码 | 含义 |
|--------|------|
| 0 | 成功 |
| 2 | 取数不完整 / 入参错误 / 产物缺失 |
| 3 | 降级态被 `commit` 拒绝 |
| 4 | `eval` 四指标未达阈值 |

## 错误码表

| 错误码 | 场景 | 后续动作 |
|--------|------|----------|
| `SPACE_FETCH_INCOMPLETE` | 任一路取数不完整（分页中断 / 超时 / 缺列） | 拒绝跑批，补齐后重跑 |
| `SCHEMA_FIELD_RENAMED` | 接口字段改名 | 联系资产科对齐字段规范 |
| `TREE_AMBIGUOUS_SOURCE` | 台账同层同名冲突 |  subtree 降级为 ambiguous，交物业核对 |
| `MODEL_UNREACHABLE` | 模型不可达 / 超时 / 5xx 重试耗尽 | 降级为唯一精确命中，禁止 commit |
| `WB_CONFLICT_409` | 写回幂等冲突 | 复用既有回执号（视为成功） |
| `WB_VERSION_422` | 位置码不属于本批台账版本 | 转 `pending_writeback` |
| `WB_RETRY_EXHAUSTED` | 写回 5xx / 超时重试耗尽 | 转 `pending_writeback` |
| `CONFIRM_MISSING` | 未确认行 | 跳过并计数，不写回 |
| `LAYER_STRUCTURE` / `LAYER_DICTIONARY` / `LAYER_CONSISTENCY` | 三层校验失败 | 按层归因，报表定位 |

## 典型用法

```bash
# 早班跑批（离线确定性判定）
python -m delivery_locate batch --inbox inbox/2026-11-19 --out out/2026-11-19 --no-model

# 走空间资产接口取数（需配 SPACE_BASE_URL / SPACE_API_TOKEN）
python -m delivery_locate batch --inbox inbox/2026-11-19 --out out/2026-11-19 --space-source api

# 人工在 xlsx 上改完歧义行、填确认列后提交
python -m delivery_locate commit --out out/2026-11-19

# 复看批次（机器可读）
python -m delivery_locate report --out out/2026-11-19 --json

# 金标准复算四指标
python -m delivery_locate eval --gold tests/gold/
```
