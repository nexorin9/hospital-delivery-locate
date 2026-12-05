# 输出样例与终端回显

本文收全部实跑输出样例。README 只留摘要与指路链接；所有片段来自本机 `python -m delivery_locate` 的真实 stdout 与真实导出文件，不是设计稿。

## 1. 基准批次：8 单 / 16 端点

复现命令：

```bash
cd hospital-delivery-locate
PYTHONPATH=src python3.11 -m delivery_locate batch \
  --inbox tests/samples --out out/slice --no-model
```

### 1.1 120 列终端回显

```text
批次 · 台账版本 SPT-2026-11-01
读取配送单 8 单（脏行 1 条已记未处理）
端点判定 16 个：已指派 13 · 歧义待确认 2 · 未处理 1
  已指派 YC-20261119-0001 start → DEPT-SURG-2       命中原话「普外二病区」
  已指派 YC-20261119-0001 end   → ROOM-SURG-2-312   命中原话「312 房」
  待确认 YC-20261119-0003 end   → 同层命中 2 个在册位置，无法判定唯一去向
  未处理 YC-20261119-0004 end   → 终点描述为空，无法定位位置
产物 out/slice/站点指派表.xlsx（16 行判定）
产物 out/slice/歧义待确认.csv（2 行）
产物 out/slice/未处理.csv（2 行）
产物 out/slice/审计.json（回指校验 13/13）
产物 out/slice/报告.md
产物 out/slice/别名维护表.csv
```

对应真实截图：

| 状态 | 截图 |
|------|------|
| 满数据终端（120 / 160 列） | [`../docs/screenshots/04-满数据-终端.png`](screenshots/04-满数据-终端.png) |
| 满数据 xlsx | [`../docs/screenshots/05-满数据-xlsx.png`](screenshots/05-满数据-xlsx.png) |

### 1.2 站点指派表行样例

xlsx 共 14 列，冻结首行，命中原话列固定宽度，超 200 行自动分页签。

| 订单号 | 起点描述 | 起点位置码 | 终点描述 | 终点位置码 | 命中原话 | 状态 | 排除理由 |
|--------|----------|------------|----------|------------|----------|------|----------|
| YC-20261119-0001 | 住院楼 2 层 普外二病区 | DEPT-SURG-2 | 外科楼 3 层 普外二病区 312 房 | ROOM-SURG-2-312 | 312 房 | assigned | 315房楼层不一致 |
| YC-20261119-0003 | 门诊楼 2 层 儿科 | DEPT-PED-CLINIC | 儿科 | （空） | （空） | ambiguous | 同层命中 2 个在册位置 |
| YC-20261119-0004 | 住院楼 1 层 大厅 | DEPT-LOBBY | （空） | （空） | （空） | unprocessed | 终点描述为空，无法定位位置 |

### 1.3 歧义行与未处理行

```text
歧义待确认.csv
订单号,端点,原始描述,候选位置码,被排除兄弟节点,排除理由
YC-20261119-0003,终点,儿科,"DEPT-PED-CLINIC|DEPT-PED-WARD",其他儿科节点,同层命中 2 个在册位置，无法判定唯一去向

未处理.csv
订单号,端点,原始描述,原因码,中文原因
YC-20261119-0004,终点,,EMPTY_ENDPOINT,终点描述为空，无法定位位置
（无订单号脏行）,终点,外科楼3层,EMPTY_ORDER_NO,订单号为空
```

歧义态双表面证据：[`screenshots/06-歧义态-xlsx.png`](screenshots/06-歧义态-xlsx.png) 与 [`screenshots/06b-歧义态-终端.png`](screenshots/06b-歧义态-终端.png)。

### 1.4 审计片段

```json
{
  "tree_version": "SPT-2026-11-01",
  "assignment_count": 16,
  "quote_span_verification": {"checked": 13, "matched": 13, "rate": 1.0},
  "audit_field_completeness": {"rate": 1.0},
  "error_code_distribution": {"TREE_AMBIGUOUS_SOURCE": 1, "EMPTY_ENDPOINT": 1}
}
```

## 2. 七态回显

| 状态 | 真实回显 | 截图 |
|------|----------|------|
| 加载 | `已处理 41/60（68%）` 原地覆写进度行，结束后只留运行摘要 | [`03-加载态-进度行.png`](screenshots/03-加载态-进度行.png) |
| 空：inbox 为空 | `本批没有待指派的配送单（inbox 为空）` / 下一步 `把当班配送单导出表放进 inbox/<日期>/ 后重跑 batch` | [`01-空态.png`](screenshots/01-空态.png) |
| 空：全命中 | `本批 60 单全部命中，无歧义、无未处理` | 同上模板，取自真实批次计数 |
| 错：取数失败 | `候选集取数不完整，已拒绝跑批：空间资产接口第 3 页超时（重试 2 次仍失败）` / 下一步 `补齐取数后重跑 batch；本批未产出任何指派，不会写回` | [`02-错态-拒绝跑批.png`](screenshots/02-错态-拒绝跑批.png) |
| 降级 | `模型不可达，已降级为精确匹配；本批只产出唯一精确命中，其余标未处理；本批禁止提交` / 下一步 `恢复模型服务后重跑本批；当前批次禁止提交` | [`07-降级态.png`](screenshots/07-降级态.png) |
| 歧义 | `命中 2 个同层节点，拒绝指派：住院楼/2F/儿科、门诊楼/2F/儿科` | [`06b-歧义态-终端.png`](screenshots/06b-歧义态-终端.png) |
| 未处理 | `地址描述未命中台账里任何在册位置` | 见 `未处理.csv` |

## 3. 人工确认后提交

```bash
# 1) 在 xlsx 上把歧义行确认好，填「人工确认 / 确认人 / 确认时间」
# 2) 提交，只写回确认行
PYTHONPATH=src python3.11 -m delivery_locate commit --out out/slice

# 成功回显
确认行 13 条 · 写回成功 13 条 · 复用幂等回执 0 条 · 待写回 0 条
```

降级态提交会被拒绝，退出码 3；未确认行跳过并计数，错误码 `CONFIRM_MISSING`。

## 4. 金标准复算

```bash
PYTHONPATH=src python3.11 -m delivery_locate eval --gold tests/gold/
```

```text
precision              1.0000
recall                 1.0000
ambiguity_reject_rate  1.0000
unprocessed_rate       0.0000
counts: tp=26 fp=0 fn=0 tn=34 total=60
```
