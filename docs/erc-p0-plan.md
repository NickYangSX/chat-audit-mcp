# ERC / Evidence-MCP 方案定稿

> **状态：ERC P0 已实现完成（2026-12-07，随 chat-audit-mcp v0.4.0 发布并入库）。**
> 本文仍是 P0 的设计契约——后续若改语义，先改这里再改代码；但「一行代码未写」
> 的开工前状态早已过期，以下 §2–§7 的约定均已落地并经测试锁定。
>
> **已落地**：`models.py`、`propositions.py`、`evidence.py`、`judge.py`、
> `adapter.py`、`receipt.py` 六模块（位于 `packages/evidence-mcp/src/evidence_mcp/erc/`，
> 已随 tag `v0.4.0` 入库）+ 静态 `docs/erc.schema.json` + 可运行垂直切片
> `examples/erc_vertical_slice.py` + 分层测试。全量 **390 passed / 18.606s OK**
> （295 已发布基线 + 95 ERC 增量；证据见 `docs/test-records/erc-p0-full-suite-390-0.3.2.md`）。
> CI 在 Python 3.11 / 3.12 / 3.13 全绿。
>
> **遗留事项（明确未做，勿当成已完成）**：
> 1. **未接入 MCP server**：ERC P0 没有新增工具、没有改 prompt，`trust_gate` / 
>    `resolve_decision` 的三态判定未动；契约 §4.1 的边界保持不变。
> 2. **P1 项仍留空**：`TREND` 命题、行业 profile、通用置信度分数、自动补查执行、
>    来源独立性图、LLM 参与最终判定、复合命题（AND/OR/NOT）、regex
>    （P0 只支持 `exact_field`）。
> 3. **跨语言规范 JSON 兼容未承诺**：见 §7.3，留 P1 另定规范。
> 4. **独立包尚未按 ERC 发布**：`evidence-mcp` 的 PyPI 分发与安装验证见
>    `packages/evidence-mcp/README.md`；ERC 目前在 monorepo 源码与 0.4.0 包内可用。
> 5. **收据不是证明**：`input_digest` 非签名；收据只证明协议内部一致与可重放，
>    不证明来源真实性、数据未被篡改或真人批准过任何步骤（见 §6、§7.7 边界）。

## 0. 背景与定位

**起点**：chat-audit-mcp / evidence-mcp 的工程完成度高，但"创新价值低"——问题不在代码，在缺一个"命名的判断"。

**核心判断（项目的一句话）**：

> 数据的完整性 / 可信度，应该和数据的传输一起被携带——而不是默认数据是完整的。

即"给数据加一个可信度信封"。P0 要做的是把这个判断落成一个**可被机器检验的证据充分性判定协议**（ERC）。

**定位**：不是"数据完整性库"（已做到），不是"证据操作系统"（三年愿景），而是夹在中间的"证据充分性判定协议的雏形"。

## 1. 核心创新点（定稿）

> 把"证据够不够"从模型的隐含判断，变成有输入、有规则、有理由、可复核的协议判定；证据不足时，系统有权给出 `unknown`，而不是编一个确定答案。

不是发明新技术，是"协议级组合创新 + 表达"——把成熟的"数据完整性 / 证据链 / 审计"思想，装进一个可被机器检验的判定协议。

## 2. 第一版边界

### 做（四件）

| # | 件 | 关键约束 |
|---|---|---|
| 1 | 结构化证据对象 | 带来源定位。`quote_verified` 只表示"引用定位通过"，`claim_verified` 只表示"claim 与来源字段的对应可核对"，**都不表示命题为真**。 |
| 2 | 确定性判定器 | 状态 `pass / fail / unknown / not_applicable`；`fatality` 由命题编译确定；`overall` 由固定规则推导，**LLM 不参与**。 |
| 3 | 旧五门保守适配层 | 只映射旧报告**能支持的**，不够的留 `unknown`；**不宣称语义等价**。 |
| 4 | 可复核判定收据 | 固定记录：规范化输入**快照** + 规则版本 + 判定器版本 + 逐项理由 + 轨迹。 |

### 不做（明确划掉，留 P1）

`TREND` 命题、行业 profile、通用置信度分数、自动补查执行、来源独立性图、LLM 给最终判定、复合命题（AND/OR/NOT）、regex（P0 先只 `exact_field`）。

## 3. 语义规范（P0-1，先于代码）

### 3.1 对象

**EvidenceRequirement（ERC）—— Agent 侧声明**

```json
{
  "proposition": {
    "type": "EXISTS | ABSENT",
    "match": { "kind": "exact_field", "field": "...", "value": "..." },
    "range": { "start": "...", "end": "..." }
  }
}
```

> **P0 删除 `coverage` 字段**：以 `proposition.range` 为唯一判定范围，避免"两个范围谁优先"的歧义。`coverage` 若将来要保留，必须定义为"需求方要求覆盖的目标"，且不得参与判定。
> `tolerance` 在 P0 无定义，**不放入 schema**。

**EvidenceDeclaration —— 数据源侧声明（主张，不是事实）**

```json
{
  "coverage_verification": {
    "status": "verified | declared_only | conflicting",
    "verified_range": { "start": "...", "end": "..." },
    "basis": {
      "source_snapshot_id": "...",
      "query_range": { "start": "...", "end": "..." },
      "query_filters": [],
      "pagination_exhausted": true,
      "parse_errors": 0,
      "adapter_version": "...",
      "verifier_version": "...",
      "basis_refs": ["..."]
    }
  },
  "query_verification": {
    "status": "complete | truncated | filtered | unknown",
    "reason": "..."
  },
  "gaps": [ { "kind": "...", "repairability": "repairable | unrepairable | unknown" } ]
}
```

> **`verified` 不是自我声明**：它是**适配器/验证器**根据 `basis` 里的可核验材料（快照、查询范围、分页是否取尽、解析错误、版本）生成的结果。只有 `basis` 满足预设条件，`status` 才能是 `verified`；无法核验的输入 → `declared_only` 或 `unknown`。`basis` 是**结构化、可核验**的，不是自由文本。
> **`query_verification` 独立于覆盖**：范围覆盖了 ≠ 查询在范围内查全了（可能被结果上限截断、过滤不同、分页没取完、解析丢记录）。

**EvidenceObject —— 具体证据（可校验）**

```json
{
  "source_id": "...", "snapshot_id": "...",
  "quote": "...", "span": [i, j],
  "claim": { "field": "...", "value": "..." },
  "claim_source": { "snapshot_id": "...", "field_path": "..." },
  "match": { "kind": "exact_field", "field": "...", "value": "..." },
  "extractor_version": "...",
  "quote_verified": true,
  "claim_verified": true
}
```

> **`quote_verified` 与 `claim_verified` 分开**：
> - `quote_verified`：引用位置可核对（原文存在该 span）
> - `claim_verified`：claim 与来源字段的**对应关系**可核对（`claim_source.field_path` 在同一 `snapshot_id` 里确实产出该值）
> - **两者都不等于**原文为真或命题为真
> - `exact_field` 的 claim 必须能从固定快照按确定字段路径直接读取；无法回溯的 claim 不得当作已验证见证

**JudgmentReceipt —— 判定收据**

```json
{
  "overall": "satisfied | partially_satisfied | unsatisfied | indeterminate",
  "obligations": [ { "id": "...", "status": "...", "fatality": "fatal | non_fatal", "reason": "..." } ],
  "rules_version": "...", "judge_version": "...",
  "input_digest": "...", "input_snapshot_ref": "...",
  "trace": []
}
```

### 3.2 状态

| 状态 | 含义 |
|---|---|
| `pass` | 有证据证明该义务满足 |
| `fail` | 有证据证明该义务不满足 |
| `unknown` | 现有材料无法判断 |
| `not_applicable` | 该义务不适用于当前需求 |

**P0 不使用 `not_applicable`**：编译器只产出上表 §3.2 的固定义务集，不会标记任何义务不适用；`derive_overall()` 中"全为 N/A 视为编译器错误"是防御性代码，留 P1 的 profile / `TREND` 使用。

`fatality` 与 `status` 正交；**`fatality` 由命题类型在编译阶段固定**，不接受外部传入：
- `EXISTS`：`EXISTENCE_WITNESS` 义务 = `fatal`
- `ABSENT`：`COVERAGE_VERIFIED`、`QUERY_COMPLETE`、`COUNTEREXAMPLE_ABSENT` 三个义务 = `fatal`

### 3.2.1 ReasonCode（稳定判定码）

`Obligation.reason_code` 用固定枚举表达判定理由，`trace` 只存它；自由文本
`reason` 仅供展示，不参与判定。P0 枚举值（9 个）：

| code | 含义 |
|---|---|
| `witness_found` | 找到有效见证 |
| `candidate_unverified` | 有匹配候选但核实未通过 |
| `scope_unproven` | 覆盖或查询范围未证实 |
| `no_witness_in_complete_scope` | 覆盖与查询均已证实范围内无有效见证（0.1.1 起，原该分支误用 `scope_unproven`） |
| `coverage_verified` | 覆盖已验证且覆盖命题范围 |
| `query_complete` | 查询已完成 |
| `query_incomplete_or_unknown` | 查询未完成或状态未知 |
| `counterexample_found` | 找到有效反例 |
| `no_counterexample` | 未找到反例 |

新增或修改 `ReasonCode` 必须同步更新 `RULES_VERSION` / `JUDGE_VERSION`、测试与本文档；
不得在既有版本里静默改动语义。

### 3.3 整体判定规则（固定、确定性）

按顺序推导，第一个命中即返回：

1. 存在 `fatal` 义务且 `status == fail` → `unsatisfied`
2. 否则存在 `fatal` 义务且 `status == unknown` → `indeterminate`
3. 否则所有 `fatal` 义务 `status == pass`，且所有义务 `status ∈ {pass, not_applicable}` → `satisfied`
4. 否则 → `partially_satisfied`

**编译器约束**：`compile_requirement()` 必须为每个命题产出**非空且预期**的义务集合；若所有义务意外变成 `not_applicable`，视为编译器错误（抛异常），**不得**因此得到 `satisfied`。

### 3.4 EXISTS / ABSENT 语义

| 命题 | 找到有效见证 | 没找到 + 覆盖已验证 + 查询完整 | 其他（没找到 + 未验证/截断） |
|---|---|---|---|
| `EXISTS` | `pass` | `fail` | `unknown` |
| `ABSENT` | `fail` | `pass` | `unknown` |

**ABSENT 判 `pass` 的两个硬前提（缺一不可）**：
1. `coverage_verification.status == "verified"` 且 `verified_range ⊇ proposition.range`
2. `query_verification.status == "complete"`

**"覆盖已验证" ≠ "来源声称完整"**；**"范围覆盖" ≠ "在范围内查全"**。任一不满足 → `unknown`。

### 3.5 有效证据筛选（"找到"的定义）

"找到" = 存在一条证据满足**全部**条件：

1. `quote_verified == true`
2. `claim_verified == true`（claim 能回溯到固定快照的字段）
3. `match.kind` 与 `proposition.match.kind` **相同**
4. 机械匹配通过（`exact_field`：`proposition.match.field == evidence.match.field == evidence.claim.field` 且 `proposition.match.value == evidence.match.value == evidence.claim.value`；字段与值都一致才算匹配，防止"同值不同字段"自说自话）
5. `claim_source.snapshot_id` 与判定所用快照一致

无效或不相关证据**不算"找到"**。`span.end > len(quote)` 表示引用范围超出原文，属于**证据不足**（不是输入无效）：该项降级为无效项，既不算见证也不算候选，不抛校验异常。

### 3.6 测试向量（P0-1 产出，先于实现）

| # | 命题 | 找到有效见证 | 覆盖已验证 | 查询完整 | 期望 |
|---|---|---|---|---|---|
| 1 | EXISTS | 是 | 任意 | 任意 | `pass` |
| 2 | EXISTS | 否 | 是 | 是 | `fail` |
| 3 | EXISTS | 否 | 否 | 任意 | `unknown` |
| 4 | ABSENT | 是 | 任意 | 任意 | `fail` |
| 5 | ABSENT | 否 | 是 | 是 | `pass` |
| 6 | ABSENT | 否 | 否 | 任意 | `unknown` |
| 7 | ABSENT | 否 | 是 | 否（truncated） | `unknown` |
| 8 | 同一份不完整数据：EXISTS 找到见证 | 是 | 否 | 任意 | `pass`（存在性无需全覆盖） |
| 9 | 同一份不完整数据：ABSENT 没找到 | 否 | 否 | 任意 | `unknown` |
| 10 | ABSENT：`declared_only`（来源自称完整但未验证） | 否 | 否 | 是 | `unknown`（不得 pass） |
| 11 | ABSENT：claim 无法回溯（`claim_verified=false`）但有 quote | 否 | 是 | 是 | `unknown`（不算找到/不算不存在） |
| 12 | ABSENT：`match.kind` 与命题不一致的证据 | 否 | 是 | 是 | `unknown`/`pass`（该证据被筛掉，按 5 判 pass） |

**分水岭**：#8/#9（同一份不完整数据，EXISTS 能出结论、ABSENT 不能）；#10（声明完整 ≠ 已验证完整）；#11（引用存在 ≠ claim 可回溯）。

### 3.7 边界与输入校验

- 时间统一 **UTC RFC3339**，区间语义统一**半开 `[start, end)`**
- 空区间、`start >= end`、非法时间格式 → **抛校验错误**（不生成 unknown 收据）
- 未知命题类型、未知 `match.kind`、未知状态枚举 → **抛校验错误**
- **结构错误 ≠ 证据不足**：前者抛异常，后者生成 `unknown` 收据。两者不能混淆。
- `coverage_verification.verified_range` 只在 `status == "verified"` 时有值；`declared_only` / `conflicting` 必须为 `null`，否则视为结构错误（抛校验异常）。

### 3.8 三值逻辑的边界（P1 提示）

`NOT(unknown) == unknown` 是**三值逻辑的独立单测**，不代表 P0 支持复合命题。P0 只有 `EXISTS` / `ABSENT`，不开放 `AND / OR / NOT`；组合逻辑留 P1。

## 4. 实现约定

### 4.1 技术栈（需先确认，见 §4.4）

- 纯 Python 函数：命题编译、证据校验、义务判定、整体归并均不访问网络 / 存储 / LLM
- pytest：覆盖 12 条语义向量 + 边界
- 可选 Hypothesis：区间、状态组合、归并规则的不变量
- SHA-256 + 规范 JSON：`input_digest`；记录规范化格式版本
- 不引入数据库、Agent 框架、MCP 服务层改造

**P0 不做 regex**：`match.kind` 先只支持 `exact_field`，避免不受信任正则/ReDoS 风险。regex 留 P1，且届时固定 `fullmatch` 语义 + 限长度 + 限时间。

### 4.2 目录结构

```text
packages/evidence-mcp/src/evidence_mcp/erc/
  models.py          # 四类对象、枚举、输入校验
  normalize.py       # UTC 时间、规范化序列化
  propositions.py    # EXISTS / ABSENT → 固定义务（含 fatality 分配）
  evidence.py        # 来源、span、claim、match 校验（有效证据筛选）
  judge.py           # 逐项判定 + overall 归并
  receipt.py         # digest、收据、受控 replay
  adapter.py         # 旧 completeness 报告的保守映射
tests/erc/
  test_vectors.py    # 12 条语义向量
  test_validation.py # 边界/非法输入
  test_adapter.py
  test_receipt.py
  test_end_to_end.py # §7.7 垂直切片：同一份输入、两个命题
examples/
  erc_vertical_slice.py # §7.7 可运行端到端切片
```

> **实际落地（2026-12-06）对齐说明**：UTC 时间解析与规范化序列化并入
> `models.py` / `receipt.py`，未单独拆出 `normalize.py`；`docs/erc.schema.json`
> 是手写静态 schema，运行时不生成、不引入依赖。下表目录是设计期规划，
> 以实现为准，避免"文档写了文件却不存在"的漂移。

### 4.3 判定核心三段式

```python
def satisfice(requirement, declaration, evidence):
    obligations = compile_requirement(requirement)
    results = evaluate_obligations(obligations, declaration, validate_evidence(evidence))
    overall = derive_overall(results)
    return build_receipt(requirement, declaration, evidence, results, overall)
```

### 4.4 待确认：Pydantic vs 零依赖（开工前必须定）

evidence-mcp 现有定位是 **dependency-free library**（README 已写明）。引入 **Pydantic v2** 会破坏这个定位。三个选项：

| 选项 | 优点 | 代价 |
|---|---|---|
| A. 标准库 dataclass + 手写校验 | 保持零依赖 | 校验代码更多 |
| B. Pydantic v2 作为**可选**依赖 | 校验强、JSON Schema 现成 | 需设计"无 Pydantic 时降级" |
| C. 直接引入 Pydantic 作为硬依赖 | 最省事 | 破坏"零依赖"定位 |

**已拍板：选 A（标准库 dataclass + 手写校验），保持 dependency-free。** Pydantic 留到 P1 或作为可选 extra。

### 4.5 models.py 实现约定（开工前锁定）

`models.py` 按以下约定实现：

1. **结构用 dataclass 表达**，固定取值用 `Enum`（命题类型 `PropositionType`、义务状态 `ObligationStatus`、`Fatality`、`VerificationStatus`、`MatchKind`、`OverallStatus`）。
2. **构造时严格校验**：缺字段、未知字段、错误类型、非法时间范围 → 明确抛校验异常（`ERCValidationError`），**不做静默类型转换**（例如不把 `"1"` 静默转成 `1`）。
3. **提供 `from_dict()` / `to_dict()`**：内部 dataclass 的实现细节不是稳定协议格式；dict 表示才是对外契约，两边转换显式。
4. **时间标准化**：统一解析为 UTC RFC3339；校验半开区间 `[start, end)` 的 `start < end`；时区一律 UTC。
5. **区分两类失败**：
   - 输入无效（结构错、类型错、区间非法）→ **抛校验异常**，不进判定
   - 证据不足（合法输入但缺验证材料）→ **进判定流程**，产出 `unknown`
6. **版本分离**：`PROTOCOL_VERSION`（协议语义版本）与 `NORMALIZATION_VERSION`（规范化格式版本）独立维护；JSON Schema 若需要，P0 提供**静态 schema 文件**，不为生成它引入运行时依赖。

## 5. 验收标准（P0 只证这一条）

> 同一份声明，在不同命题要求下，能产生确定、保守、可追溯的不同判定。

五条硬验收：

1. 同一缺口在不同需求下判定**不同**（EXISTS vs ABSENT）
2. 来源声明不完整时降级为 `indeterminate`，**不是**编个答案
3. 覆盖不足时**绝不**输出"已证明不存在"
4. **声明完整但未验证（`declared_only`）时，ABSENT 未找到必须是 `unknown`**
5. **查询被截断（`truncated`）时，ABSENT 未找到必须是 `unknown`**

## 6. 信任边界（必须写进实现）

- `Declaration` 是**主张**，不是事实；`verified` 必须由适配器/验证器根据可核验 `basis` 产生，不是来源自填
- `quote_verified` 只证明"引用定位通过"；`claim_verified` 只证明"claim 能回溯到固定快照字段"；**两者都不证明原文/命题为真**
- 判定器**只判**它能用可校验证据机械验证的内容；需要 LLM 语义解释的匹配 → `unknown`
- `input_digest` 只用于识别"输入是否变化"，**不等于**来源真实性认证或数字签名
- `replay` 必须读取**固定输入快照 + 固定规则版本 + 判定器版本**；只存 URL / digest、内容已变，不能声称"同输入同规则必得同结果"
- 结构错误（非法输入）抛异常；证据不足（缺验证材料）生成 `unknown` 收据。两者不混

## 7. P0 后半实施定稿（2026-12-06，外部审查后优化）

### 7.1 收据：三个摘要，各自回答不同问题

| 值 | 输入 | 变化含义 |
|---|---|---|
| `input_digest` | 规范化后的 `requirement.to_dict()` + `declaration.to_dict()` + 证据快照内容 | 数据或声明变了 |
| `execution_fingerprint` | `input_digest` + `protocol` / `normalization` / `rules` / `judge` / `adapter` 五个版本 | 规则或判定器版本变了 |
| `receipt_digest` | 完整收据（obligations + overall + trace + 上述两个摘要 + 版本） | 收据输出内容变了 |

**版本变化不改变 `input_digest`**，只改变 `execution_fingerprint`；不得把两者混成一个值。

### 7.2 校验收据 ≠ 重放判定

- `verify_receipt()`：只验证摘要、版本与收据结构自洽，**不重新执行证据判定**；但
  `derive_overall(obligations)` 属于零成本的**内部一致性**推导，必须检查：若与收据
  `overall` 不符，报 `OVERALL_MISMATCH`。这不重跑证据筛选，也不是重放。
- `replay_judgment()`：通过注入的 snapshot loader 取回固定输入，核对内容摘要，再以同一 `judge_version` / `rules_version` 重新执行判定；再比较结果。
- 快照取不到、内容摘要不符、旧版判定器不可用 → 返回 `not_replayable` 与具体原因，**不得**说成“重放成功”。
- “收据内部一致”只证明没被篡改，不证明按同规则重跑会得到同一结果。

### 7.3 规范化摘要边界（P0）

- 摘要基于各对象协议 `to_dict()` 格式，**不基于 dataclass 内部结构**。
- 固定 UTC RFC3339 字符串；拒绝 NaN / Infinity 与不支持类型。
- 明确字符串、数组与可选字段的 JSON 表示；本 P0 **不宣称跨语言规范 JSON 兼容**，跨语言需求留 P1 另定规范。
- `trace` 只用稳定 `reason_code` 与结构化引用；自由文本 `reason` 仅供展示，不作判定依据。

### 7.4 五门适配：逐字段、保守、不补语义

- 以仓库真实 `IntegrityAssessment` / `CompletenessCategory` / `FetchStatus` 为准，不预设类别名。
- 保留原始报告对象；每个 ERC 声明字段写明来源，旧报告支撑不了就置 `unknown` / `declared_only`，不推断。
- `COMPLETE` 本身**不等于** `verified`；只有具备可核验 basis（明确范围、查询完成、边界引用）才允许 `verified`。仅给一段 `basis` 文本不够。
- **`pagination_exhausted` / `parse_errors` 是三态，未知必须原样保留**：`CoverageBasis`
  两字段类型为 `bool | None` / `int | None`；`None` 表示未知，禁止在适配器里转成
  `False` / `0`。basis 原样记录输入，`downgrade_reasons` 记
  `PAGINATION_EXHAUSTION_UNKNOWN` / `PARSE_ERROR_COUNT_UNKNOWN`，两者不得字面打架。
- `verified` 的判定只接受**显式**条件：`pagination_exhausted is True`、
  `type(parse_errors) is int and parse_errors == 0`（`type` 排除 `False == 0` 的布尔混入）。
  `None` 与正整数都不通过；未知绝不能被升级成已验证。
- 截断、分页未穷尽、结果上限、解析错误分别映射为对应 gap；缺失信息不得合成一个模糊 `PARTIAL`。
- 旧报告无法说明可修复性时，`repairability` 必须为 `unknown`，不由 gap 类型猜动作。
- 验收要测“每种旧报告最多能支撑什么结论”与“缺哪些信息必须降级”，不是只测“都有映射”。

### 7.5 测试分层（12 条为总数，不混装）

- **A 命题语义向量（8 条）**：EXISTS/ABSENT × 见证/覆盖/absent 前提；#8 用同一份不完整数据验证不对称。
- **B 证据校验专项（至少 2 条）**：span/quote 无法核验、claim 无法回溯或 match 类型不一致；结构非法抛异常，合法但无法验证走 `unknown` 义务。
- **C 适配与收据专项（至少 2 条）**：信息不足保守降级且旧 API 不变；数据变化与规则版本变化分别识别，`verify_receipt` 与 `replay_judgment` 不是同一操作。
- regex 单独测试；P0 只支持 `exact_field`，不拿“值不相关”冒充 regex 向量。

### 7.6 实施顺序（按审查意见调整）

1. 盘点真实五门接口（已做，不改旧 API）
2. 先做 8 条命题语义向量，钉死 ABSENT 两个硬前提
3. adapter：只映射测试证明能支撑的字段，缺信息降级
4. receipt：三摘要分离
5. `verify_receipt()` 与真正的 `replay_judgment()`
6. 静态 schema + 漂移测试
7. 旧测试 + 端到端 demo（同一不完整数据：EXISTS 可 pass，ABSENT 仍 unknown）

### 7.7 端到端垂直切片（第 7 步的落地定义）

输入固定为**同一份不完整数据**，不构造两套夹具：

- 旧五门报告：`assess_completeness(..., scope_coverage_proven=False, ...)`
  → `SCOPE_COVERAGE_UNPROVEN` / `fetch_status=PARTIAL` / `is_truncated=True`
- 经 `adapt_completeness()` 保守降级：`coverage_verification.status=declared_only`、
  `query_verification.status=truncated`，降级原因留在 `downgrade_reasons` 可查
- 证据快照：单条有效见证（`quote_verified` / `claim_verified` 为真，
  三方 `(field, value)` 全等，`snapshot_id` 一致）

链路：`assess_completeness` → `adapt_completeness` → `run_judgment` →
`build_receipt` → `verify_receipt` → `replay_judgment`（loader 返回
`snapshot_payload`）。**两个命题共用同一 declaration 与同一条证据**，只换
`proposition.type` 与 `match.value`：

| 命题 | 该证据 | 期望 overall | 理由 |
| --- | --- | --- | --- |
| `EXISTS`（找见证里的值） | 命中 | `satisfied` | 存在性无需覆盖完整 |
| `ABSENT`（找另一个值） | 被 §3.5 筛掉，非反例 | `indeterminate` | 覆盖未验证 + 查询截断，不得宣称"已证明不存在" |

验收断言：两分支 `verify_receipt().valid` 为真、`replay_judgment()` 为 `MATCH`；
两份收据的 `input_digest` 因 `requirement` 不同而不同，`execution_fingerprint`
随之不同；`trace` 只含稳定 `reason_code`。这是 §5「同一份声明，在不同命题
要求下产生确定、保守、可追溯的不同判定」的最小可运行证明。

**边界**：切片证明的是协议内部判定一致，不证明来源真实性，不证明数据没被
篡改（`input_digest` 不是签名），也不证明有真人批准过任何步骤。

