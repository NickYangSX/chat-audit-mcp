# 通用数据接收完整性判定协议 — 跨语言实现规范（Wire v0.2 / evidence-mcp 0.1.2）

> 本文件是跨语言一致性验证的**唯一规范来源**。你不应读取任何 Python 参考实现或 `evidence_mcp` 包源码；只依据本规范与 `vectors/` 下的数据独立实现。
>
> 基准：`evidence-mcp 0.1.2`，`RULES_VERSION = JUDGE_VERSION = 0.1.1`。相对 Wire v0.1（0.1.0）的唯一 wire 变化是 `IntegrityAssessment` 新增 `deficiencies` 字段；五闸门判定结论与终态短路不变。
>
> 目标：把「这批数据到底收齐了没有」表达为可编程、跨语言、无副作用的判定，而不是把「未知」当成「没有」。
> 适配器**只做接收判断**（是否收齐、是否丢帧、是否断页、是否截断、是否解析错误），**不对数据源内容做业务判定**（不判断温度是否超标、工单是否合格）。

---

## 1. 实现范围

每种语言需提供一个可执行入口，从 stdin 读取一个 JSON 任务，向 stdout 输出一个 JSON 结果（stdout 只输出 JSON，不要日志/提示文字）：

```json
{"task": "assess", "cases": [ <GateCase>, ... ]}
{"task": "adapter", "cases": [ <AdapterCase>, ... ]}
```

输出统一为：

```json
{"language": "typescript", "results": [ ... ]}
```

其中 `results` 与输入 `cases` 一一对应、顺序一致。

### 1.1 `assess` 任务

每个 `GateCase`：

```json
{
  "id": "g-000",
  "bundle": {
    "source_exhausted": true,
    "record_errors": 0,
    "scope_coverage_proven": true,
    "results_exhausted": true,
    "cap_has_more": false,
    "basis_refs": ["snap-1:rows-0-9"],
    "declared_start": null,
    "declared_end": null,
    "observed_first": null,
    "observed_last": null
  },
  "terminal_status": null
}
```

每个结果条目：`{"id": "...", "assessment": {...}}`（若构造守卫拒绝，则 `{"id": "...", "error": "..."}`）。

### 1.2 `adapter` 任务

每个 `AdapterCase`：

```json
{
  "id": "a-01",
  "csv_path": "F:/WorkBuddy/evidence-mvp-crosslang-v012/vectors/cases/a-01.csv",
  "start": "2026-01-01T00:00:00Z",
  "end": "2026-01-01T00:00:10Z",
  "cap_limit": null,
  "terminal_status": null
}
```

每个结果条目：`{"id": "...", "bundle": {...}, "assessment": {...}}`（若文件不存在等异常，允许返回 `bundle` 中 `source_exhausted=false` 且 `terminal_status="failed"`）。

---

## 2. Wire Schema（JSON）

### 2.1 时间

所有时间戳为 UTC RFC 3339，形如 `2026-01-01T00:00:00Z`。请求窗口为**半开区间** `[start, end)`：`start` 包含、`end` 不包含。

### 2.2 `EvidenceBundle`

| 字段 | 类型 | 含义 |
|---|---|---|
| `source_exhausted` | `bool \| null` | 源流/页遍历是否到达定义终点；`True` 通过，`False` 已知未到达，`null` 未知 |
| `record_errors` | `int \| null` | 范围内记录错误数；**非负整数或 null**（不是 boolean）；`0` 通过，`>0` 已知有错，`null` 未知 |
| `scope_coverage_proven` | `bool \| null` | 源是否覆盖请求边界；`True` 且有非空 `basis_refs` 通过，`False` 已知未覆盖，`null` 无法确定 |
| `results_exhausted` | `bool \| null` | 所有结果页是否读完；`True` 通过 |
| `cap_has_more` | `bool \| null` | **极性相反**：`False` 通过（已证无上限遗漏），`True` 确认遗漏，`null` 未知且失败 |
| `basis_refs` | `string[]` | 覆盖证明依据（快照 ID、行区间、槽位区间、缺口区间、记录 ID 等） |
| `declared_start` / `declared_end` | `string \| null` | 描述性边界，**不是证明** |
| `observed_first` / `observed_last` | `string \| null` | 实际观测到的首尾时间戳，**不是证明** |

### 2.3 三态语义（核心）

`null` 是独立的「未知」态，**禁止**降级为 `false`、`0` 或 `""`。
默认未知，只有被证明才通过。`cap_has_more` 只有 `false` 通过。

### 2.4 构造守卫（必须实现）

- `record_errors` 必须是非负整数或 `null`；负数、布尔、字符串、小数一律拒绝。
- `scope_coverage_proven == true` 时 `basis_refs` 必须非空，否则拒绝。
- 四个时间字段必须是合法 UTC RFC 3339 字符串或 `null`。
- 五个闸门字段必须存在，且值只能是其允许类型；缺失或类型错误一律拒绝。
- 拒绝时返回 `{"id": "...", "error": "..."}`，不要静默修正。

### 2.5 `IntegrityAssessment`

```json
{
  "fetch_status": "complete" | "partial" | "failed" | "denied",
  "is_truncated": true,
  "complete_for_requested_scope": false,
  "completeness_category": "...",
  "completeness_basis": "...",
  "deficiencies": ["..."]
}
```

`deficiencies` 是 **Wire v0.2 / evidence-mcp 0.1.2 新增的必需输出字段**（字符串数组，顺序固定，见 §3.3）。

---

## 3. 判定内核规则（纯函数，无 I/O）

输入：`bundle` 五闸门 + `terminal_status`（`null` / `"failed"` / `"denied"`）。

### 3.1 终态优先

若 `terminal_status` 为 `"failed"` 或 `"denied"`：
- `fetch_status = terminal_status`
- `is_truncated = false`（终态不是「部分截断」，而是明确失败/被拒；这是 v0.1.1 修正项，初版 v0.1 曾误写为 `true`）
- `complete_for_requested_scope = false`
- `completeness_category = terminal_status`
- `completeness_basis = terminal_status`
- `deficiencies = [terminal_status]`（终态绕过五闸门，只列终态失败本身）

（若 `terminal_status` 为其他值，拒绝并报 `error`。）

### 3.2 固定优先级（首次命中即返回）

所有未通过分支均满足：`fetch_status = "partial"`、`is_truncated = true`、`complete_for_requested_scope = false`。

| 序 | 条件 | `completeness_category` | `completeness_basis` |
|---|---|---|---|
| 1 | `record_errors != 0`（含 `null` 与 `>0`） | `record_errors` | `record_errors` |
| 2 | `source_exhausted != true`（含 `false` 与 `null`） | `source_scan_incomplete` | `source_scan_incomplete` |
| 3 | `scope_coverage_proven != true`（含 `false` 与 `null`） | `scope_coverage_unproven` | `scope_coverage_unproven` |
| 4 | `cap_has_more != false`（含 `true` 与 `null`） | `result_limit_reached` | `cap_has_more == true` → `result_limit_reached`；`cap_has_more == null` → `result_limit_unknown` |
| 5 | `results_exhausted != true`（含 `false` 与 `null`） | `result_page_not_exhausted` | `result_page_not_exhausted` |
| 6 | 五闸门全部通过 | `complete` | `complete`，且 `fetch_status = "complete"`、`is_truncated = false`、`complete_for_requested_scope = true` |

### 3.3 `deficiencies` 固定门序（Wire v0.2 新增）

`deficiencies` 与 `completeness_category` 的优先级**不同**：category 取首个命中的单一缺陷，而 `deficiencies` 按固定门序列出**全部**未满足门：

| 序 | 条件 | 追加字符串 |
|---|---|---|
| 1 | `source_exhausted != true` | `"source_scan_incomplete"` |
| 2 | `record_errors != 0`（含 `null` 与 `>0`） | `"record_errors"` |
| 3 | `scope_coverage_proven != true` | `"scope_coverage_unproven"` |
| 4 | `results_exhausted != true` | `"result_page_not_exhausted"` |
| 5 | `cap_has_more == null` | `"result_limit_unknown"` |
| 5 | `cap_has_more == true` | `"result_limit_reached"` |

- 五闸门全通过时 `deficiencies = []`；`deficiencies` 为空**当且仅当** `completeness_category == "complete"`（五闸门路径）。
- 注意 `record_errors` 在 category 中优先于 `source_scan_incomplete`，但在 `deficiencies` 中排在 `source_scan_incomplete` 之后。
- 终态路径（`failed`/`denied`）见 §3.1；`terminal_status` 取其他值一律拒绝并报 `error`。

---

## 4. 接收完整性适配器规范

### 4.1 CSV 数据源格式

文件开头可有 0 条或多条元数据注释行：

```
# capture heartbeat=5s
# capture frame_period=1s
# CAPTURE_ERROR
```

其后是表头 `kind,utc,payload`，数据行形如：

```
heartbeat,2026-01-01T00:00:00Z,
frame,2026-01-01T00:00:00Z,41.2
??GARBAGE??
```

- `heartbeat,<utc>,`：采集器心跳，证明采集进程在该时刻存活。
- `frame,<utc>,<payload>`：一条设备帧；`payload` 必须是有限数值。
- 其他行（包括无法解析出合法 UTC 时间戳的行）为「损坏行」。
- `# CAPTURE_ERROR` 表示采集器自身报错，源未耗尽。

### 4.2 槽位计划（期望应收）

- 以**首个心跳时间**为原点，按 `frame_period` 秒生成等间隔槽位：`origin + k * frame_period`（UTC 秒）。
- 请求窗口 `[start, end)` 内的槽位集合 = 「期望应收」。
- 心跳覆盖区间 = `[首个心跳, 末个心跳]`；帧覆盖区间同理。

### 4.3 五闸门映射

1. `source_exhausted`：文件完整读到 EOF 且无 `# CAPTURE_ERROR` → `true`；有 `# CAPTURE_ERROR` → `false`；文件不存在/不可读 → `false` 并设 `terminal_status = "failed"`。
2. `record_errors`：请求窗口内「可归属到槽位但 payload 非法/解析失败」的帧数 + 「无时间戳损坏行」数。无时间戳损坏行归属规则由实现者自行判断并在 `notes` 字段说明（这是已知的规范开放点）。
3. `scope_coverage_proven`：仅当 `source_exhausted == true`、`record_errors == 0`、窗口落在心跳覆盖区间内、且窗口内每个期望槽位**恰好一条**合法帧时，置 `true` 并给出非空 `basis_refs`（写明文件 ID、槽位区间、心跳区间、零错误依据）；否则置 `false`（已知缺口/重复/损坏）或 `null`（无法判断）。
4. `results_exhausted`：无分页，恒为 `true`（除非触发 `cap_limit` 截断）。
5. `cap_has_more`：若 `cap_limit` 非空且请求窗口内合法帧数 `> cap_limit`，置 `true` 并同时置 `results_exhausted = false`；否则置 `false`。
6. `declared_start` / `declared_end` / `observed_first` / `observed_last`：按描述性含义填写或留 `null`，它们不参与证明。

### 4.4 职责边界

适配器只输出接收事实与五闸门，**不输出业务结论**。例如不判断 payload 是否超过 80 ℃，不判断「是否存在异常」；业务侧基于 `assessment` 自行决定能否断言 ABSENT。

---

## 5. 已知开放点（记录到 `notes`，不要臆造标准答案）

以下细节上游未严格规定，实现者按合理方式选择，并在输出顶层加 `"notes": ["..."]` 说明：
- `basis_refs` 的具体命名粒度与格式（上游 `contract.md` 只要求非空且唯一；周期顺序源可命名 EOF、连续 seq 区间、显式缺口区间、零解析错误）
- 无时间戳损坏行如何归属到请求窗口
- 心跳覆盖区间端点与 `[start, end)` 半开边界的相交判定
- 重复帧（同一槽位多条合法帧）是否计入 `record_errors`
- 文件编码与换行符差异处理

---

## 6. 输出要求

- stdout 仅输出一个合法 JSON 对象，UTF-8 编码，不输出其他文字。
- 顶层结构：`{"language": "<语言名>", "results": [...], "notes": [...]}`。
- 不得修改 `vectors/` 下任何文件。
- 不得联网、不得调用 Python 或读取 `oracle/`（Python 基线除外）。
