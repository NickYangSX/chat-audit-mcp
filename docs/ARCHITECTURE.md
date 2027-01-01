# 架构与接口设计说明 · Architecture & Interface Rationale

这份文档回答的不是「某个函数怎么实现」，而是**「模块为什么这么划分、接口为什么长这样」**——给后来维护代码的人、以及看完代码想问「当初为什么这么定」的人看。

This document does not explain how a particular function is written. It answers **"why the modules are split this way and why the interfaces have this shape"** — for maintainers and for anyone reading the code who asks "why was it designed like this?"

它不是新协议，也不修改 wire schema；Gate B 的外部实现者依然只拿 `validation/gate-b/handout/` 那四份公开文档，本文件和 `src/chat_audit_mcp/evidence_adapters/` 都不在分发包内。

It defines no new protocol and does not change the wire schema. External Gate B implementers still receive only the four public documents in `validation/gate-b/handout/`; neither this file nor `src/chat_audit_mcp/evidence_adapters/` is part of that handout.

## 0. 一句话总纲 · Core thesis

AI 查完聊天记录时，「**没搜到**」和「**记录里本来就没有**」是两回事，但这两件事在回答里长得一模一样。这个项目要做的，不是让 AI 更会检索，而是**把「我到底查全了没有」变成一张可核对、可回放的验收单**。

When an AI searches chat records, "**nothing found**" and "**nothing exists in the records**" are different things, yet they look identical in the answer. This project is not about making AI better at retrieval; it is about **turning "did I actually check everything" into a checkable, replayable receipt**.

由此推出全项目最重要的一条铁律：

Everything below follows from one iron rule:

> **契约不创造证据，只消费证据。** 判定层不会替数据源变出索引、水位线或覆盖范围；数据源留不下边界证据，诚实的答案就是 `None`（不知道），而不是 `False`（没有）或 `0`（零条）。
>
> **The contract does not create evidence; it only consumes evidence.** The assessment layer never invents an index, a watermark, or a coverage range for a source. If a source leaves no boundary evidence, the honest answer is `None` (unknown), never `False` (no) or `0` (zero records).

这条铁律背后有一个现实前提：**错报「没有」通常比多报「有」更贵。** 在聊天审计、合规核查、工单对账这类场景里，漏掉一条真实的反对意见或违规记录，代价远大于多翻一遍、多报一次命中；所以这里宁可保守地说 `None`（不知道），也不把「没搜到」包装成「没有」。如果某个场景里错报「没有」并无代价，就不必付这套规则的复杂度。

That iron rule rests on a practical premise: **a false "absent" is usually more expensive than an extra false alarm.** In chat audits, compliance checks, and ticket reconciliation, missing a real objection or violation costs far more than one extra lookup. That is why this design keeps `None` (unknown) rather than dressing "not found" up as "does not exist". Where a false "absent" is cheap, this machinery is not worth the cost.

由这个前提长出三个实操概念：

Three working ideas follow from it:

| 概念 · Concept | 人话 · In plain words | 在本项目里 · Here |
| --- | --- | --- |
| **预期应收 vs 实际收到**<br>Expected vs received | 像收快递：先有发货清单说「本该 100 件」，再清点「实收 98 件」，才能说「少了 2 件」；只翻一遍箱子说「没找到」不是证明没有<br>Like a parcel: a manifest says "100 expected", the count says "98 received" — only then can you say "2 are missing". "I looked and found none" is not proof of absence | 适配器先声明请求范围和覆盖边界（应收），再报告五个闸门的观测事实（实收）；只有两者对得上才允许完整覆盖<br>Adapters declare the requested scope and coverage boundary (expected), then report observed gate facts (received); completeness requires the two to reconcile |
| **可核对痕迹清单**<br>Checkable trace references | 光说「我读完了」没用，得留下别人能照着复查的定位线索<br>"I read everything" is not enough; leave locators a third party can re-check | `basis_refs`、快照 ID、偏移量、声明范围与收据；`scope_coverage_proven=True` 必须附非空 `basis_refs`，有源访问权的核验者可据此反驳虚报的 COMPLETE<br>`basis_refs`, snapshot IDs, offsets, declared ranges, receipts; `scope_coverage_proven=True` requires non-empty `basis_refs`, and a verifier with source access can refute a false COMPLETE |
| **错报 ABSENT 的成本前提**<br>Cost asymmetry of false ABSENT | 把「明明有」误报成「没有」通常比多报一次「有」更贵<br>Reporting "absent" when something exists usually costs more than an extra false alarm | `unknown` 不升级为 `verified`；`EXISTS` 只需 1 条有效见证，`ABSENT` 需覆盖已核实 + 查询完整 + 无反例<br>`unknown` is never upgraded to `verified`; `EXISTS` needs one valid witness, `ABSENT` needs verified coverage + exhausted query + no counterexample |

由此划出本项目真正不同的位置：**下层只回答「资料拿全了没有」，上层 `erc/` 回答「凭这份证据，业务上最多有资格断言什么」。** 上层把命题编译成机械义务，由确定性裁判输出 `satisfied / partially_satisfied / unsatisfied / indeterminate` 和可复算收据，LLM 不参与最终判定。只做下层，会和普通的数据完整性校验库挤在同一层；上层才是这套协议的差异化所在。

That marks the project's actual position: **the lower layer answers "was everything collected?", while the upper `erc/` layer answers "what is the strongest claim this evidence permits?"** The upper layer compiles a proposition into mechanical obligations and lets a deterministic judge emit `satisfied / partially_satisfied / unsatisfied / indeterminate` plus a replayable receipt, with no LLM in the final verdict. A lower layer alone competes with ordinary data-completeness checkers; the upper layer is the differentiator.

## 1. 模块地图 · Module map

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Layer 1  src/chat_audit_mcp/ — 取数层 / 第一方参考实现                     │
│          Retrieval layer / first-party reference implementation           │
│   server.py (MCP tools, paging, cache, hashing, config)                   │
│   parsers/ (format detection, local export parsing, ScanReport)           │
│   evidence_adapters/ (3 portable reference adapters, shared common.py)    │
│   network/ · trust_* · approval* · m8ven.py · profile/ · report_*         │
│                            │ depends only on ↓                            │
├────────────────────────────┼──────────────────────────────────────────────┤
│ Layer 0  packages/evidence-mcp/ — 契约与裁判层（零运行时依赖）             │
│          Contract & assessment layer (zero runtime dependencies)          │
│   contract.py        EvidenceRequest / EvidenceBundle / EvidenceAdapter   │
│   completeness.py    five-gate decision (assess_completeness)             │
│   conformance.py     32-case public conformance suite                     │
│   erc/               proposition compile / witness / judge / receipt      │
└──────────────────────────────────────────────────────────────────────────┘
外围（均不进发布包）/ Periphery (none shipped in either wheel):
tests/  validation/  benchmarks/  examples/  docs/
```

依赖方向是**单向**的：`chat-audit-mcp` 的 `pyproject.toml` 声明 `evidence-mcp>=0.1.2`；`evidence-mcp` 的 `pyproject.toml` 没有任何运行时依赖，纯 Python 3.11+ 标准库，不碰文件、不联网、不调 LLM。

The dependency is **one-way**: `chat-audit-mcp`'s `pyproject.toml` declares `evidence-mcp>=0.1.2`, while `evidence-mcp` has no runtime dependencies at all — Python 3.11+ standard library only, with no file I/O, no network, and no LLM calls.

| 目录 / Path | 职责 / Role | 为什么在这一层 / Why here |
|---|---|---|
| `packages/evidence-mcp/` | 定义「要查什么」「观察到什么」「怎么判」，并自带考卷<br>Defines what is requested, what was observed, how it is judged, plus the test suite | 裁判必须能独立安装、独立测试，不能被任何特定数据源绑架<br>The judge must be installable and testable on its own, not hostage to any data source |
| `packages/evidence-mcp/src/evidence_mcp/erc/` | 把「某件事发生过 / 没发生过」拆成可机械核验的义务<br>Compiles "X happened / did not happen" into mechanically checkable obligations | 完整性只管查全没查全；能不能下结论是另一层判断<br>Completeness asks only whether the scope was checked; whether a claim holds is a separate judgment |
| `src/chat_audit_mcp/server.py` | MCP 工具入口、配置校验、120 秒缓存、文件哈希、分页游标<br>MCP tool entry, config validation, 120s cache, file hashing, paging cursors | 所有脏活（I/O、缓存、边界检查）留在取数层，不污染契约层<br>All messy work stays in the retrieval layer and never pollutes the contract |
| `src/chat_audit_mcp/parsers/` | 读文件头 128KB 认格式、逐条解析、产出 `ScanReport`<br>Reads the first 128KB to detect format, parses records, emits `ScanReport` | 格式识别「撞上两种就报错让你显式指定，绝不猜」<br>On ambiguous formats it errors and asks for an explicit choice — it never guesses |
| `src/chat_audit_mcp/evidence_adapters/` | 三个参考适配器：聊天导出 / 合成 JSONL / 合成邮件 CSV<br>Three reference adapters: chat export / synthetic JSONL / synthetic email CSV | 演示「第三方怎么把已有事实搬进 `EvidenceBundle`」，共用 `common.py` 保证算术一致<br>Shows how a third party maps existing facts into `EvidenceBundle` with shared arithmetic |
| `network/` | 默认关闭的外发闸门：闸门 → 白名单 → 限流熔断 → 不可信标记 → 审计日志<br>Default-off egress gate: gate → allowlist → rate limit → untrusted tagging → audit log | 聊天内容永不出本机；与完整性主链路完全解耦<br>Chat content never leaves the machine; fully decoupled from the completeness path |
| `trust_*.py` / `approval*.py` / `m8ven.py` | 检查「别人写的 MCP 能不能装」、带外 Ed25519 人工审批<br>Screens third-party MCPs, out-of-band Ed25519 human approval | 管的是安装与授权信任，不是聊天内容完整性<br>Governs install/authorization trust, not chat-content completeness |
| `profile/` | 多来源事实与带引用推断的融合、GitHub / OSV 取数<br>Fuses multi-source facts and cited inferences; GitHub / OSV fetchers | 旁路能力；事实与推断分离，无事实支撑的推断直接拒绝<br>Sidecar capability; facts and inferences are separated, unsupported inferences are rejected |
| `report_cli.py` / `report_render.py` / `trust_render.py` | 自包含 HTML 报告，不引外部资源<br>Self-contained HTML reports with no external assets | 给人看的呈现层，不参与判定<br>Presentation layer for humans; no role in assessment |
| `validation/` | Gate A / Gate B / 红队 / 盲实现 / 各 P1 实验<br>Gate A / Gate B / red team / blind-LLM / P1 experiments | 开发与验证材料，不是运行时依赖<br>Development and validation material, not a runtime dependency |

## 2. 模块为什么这么切 · Why the modules are split this way

**① 裁判和取数分开，且依赖单向。 / Separate the judge from the collector, with a one-way dependency.**
如果判定逻辑住在 `chat_audit_mcp` 里，那「我查全了」就是被验收方自己盖章，谁也复核不了。切成两层后，任何数据源（聊天导出、日志归档、邮件 CSV、FTS5 索引）只要实现 `EvidenceAdapter`，就走同一套五闸门判定和同一套 32 题一致性标准。`evidence-mcp` 反过来不 import 任何聊天代码，所以它能在 PyPI 上独立发布。

If the judgment lived inside `chat_audit_mcp`, the party being audited would stamp its own "complete" verdict. With two layers, any source (chat export, log archive, email CSV, FTS5 index) that implements `EvidenceAdapter` goes through the same five-gate judgment and the same 32-case conformance suite. `evidence-mcp` never imports chat code, so it ships independently on PyPI.

**② 事实与判定分离：适配器不交「complete」，只交事实。 / Separate facts from judgment: adapters never return `complete`.**
`EvidenceAdapter.collect_evidence(request) -> EvidenceBundle` 的返回值里**没有 `complete` 布尔值**，只有五个闸门的观测事实和 `basis_refs`。判定权统一归 `EvidenceBundle.assess()` / `assess_completeness()`。这样 category 优先级、`unknown` 语义、`deficiencies` 全在唯一一处实现，不会出现「每个数据源各判各的」。

There is **no `complete` boolean** in the return value — only observed gate facts and `basis_refs`. Judgment belongs solely to `EvidenceBundle.assess()` / `assess_completeness()`. Category priority, `unknown` semantics, and `deficiencies` therefore live in exactly one place instead of being reimplemented per source.

**③ 适配器只做映射，绝不重做解析。 / Adapters only map; they never re-parse.**
`server.py` 已经有解析器、扫描报告、缓存和哈希；`ChatExportAdapter` 的输入 `ChatScanFacts` / `ChatQueryFacts` 就是这些**上游已经算好的事实**，它只负责搬运。要是适配器自己再扫一遍文件，就会出现两份扫描报告——等于让被验收方自造证据，铁律直接破了。`common.py` 里那几个纯函数刻意「mirror `server.py` 的算术」，只为让三种适配器对半开区间、EOF、cap 的理解一致。

`server.py` already owns parsing, scan reports, caching, and hashing. `ChatExportAdapter` takes those **already-computed facts** as `ChatScanFacts` / `ChatQueryFacts` and merely maps them. An adapter that re-scanned the file would produce a second scan report — letting the audited party manufacture its own evidence, breaking the iron rule. The pure helpers in `common.py` deliberately mirror `server.py`'s arithmetic so all three adapters agree on half-open intervals, EOF, and caps.

**④ 两类事实分开，因为生命周期不同。 / Two fact structs because their lifetimes differ.**
`ChatScanFacts` 是**文件级**扫描事实（一次缓存周期内稳定），`ChatQueryFacts` 是**单次查询页**事实（每次调用都变）。拆成两个结构，是为了不让调用方误以为「覆盖证明会随翻页变化」；覆盖来自扫描与声明，不来自某一页。

`ChatScanFacts` holds **file-level** facts (stable for one cache cycle); `ChatQueryFacts` holds **per-page** facts (change on every call). Splitting them prevents callers from assuming coverage proof fluctuates with pagination — coverage comes from the scan plus the declared range, never from a single page.

**⑤ 完整性层与 ERC 层分开，因为回答的是两个问题。 / Completeness and ERC answer two different questions.**
`completeness` 回答「这次取数对得起请求范围吗」；`erc/` 回答「据此能不能断言某件事存在 / 不存在」。前者是后者的输入而非全部：就算取数完整，也要再过命题义务、有效见证和机械裁判，才允许给出结论。

`completeness` asks "was this fetch adequate for the requested scope?"; `erc/` asks "may we assert that something exists or does not exist?" The former is an input to the latter, not the whole story: even a complete fetch must still pass proposition obligations, valid witnesses, and mechanical judgment before a claim is allowed.

## 3. 核心接口为什么长这样 · Why the core interfaces have this shape

### `EvidenceRequest` —— 只描述「要什么」，不携带结论 / Describes only what is requested

- 时间区间是**半开 `[start, end)`**，闭区间会让「恰好在终点的一条消息」归属含糊；`to_dict` 用显式 UTC RFC 3339 `Z` 字符串，不依赖 Python 默认 JSON 编码器。
  The interval is **half-open `[start, end)`** so a message exactly at the boundary has unambiguous ownership. `to_dict` uses explicit UTC RFC 3339 `Z` strings rather than Python's default JSON encoder.
- `max_messages` 是**请求上限**，不是证据；流式适配器可以留 `None`。
  `max_messages` is a **request cap**, not evidence; streaming adapters may leave it `None`.
- `__post_init__` 做严格校验（时间必须 aware、end 必须晚于 start），输入格式错误直接抛 `ContractValidationError`，和「证据不足返回 unknown」是两码事。
  `__post_init__` validates strictly (timezone-aware instants, `end > start`). Malformed input raises `ContractValidationError` — distinct from returning `unknown` for insufficient evidence.

### `EvidenceBundle` —— 五个闸门 + 可核查凭据 / Five gates plus checkable references

五个字段对应五道门槛，但**极性刻意不统一，必须逐个看**：

The five fields mirror five gates, but **their polarities are deliberately not uniform** — read each one:

| 字段 / Field | 通过条件 / Pass | 含义 / Meaning |
|---|---|---|
| `source_exhausted` | `True` | 读到 EOF；`None` = 不知道有没有读完<br>Reached EOF; `None` = unknown |
| `record_errors` | `0` | 请求区间内解析错误条数；`None` = 错误数未知<br>In-scope parse errors; `None` = unknown |
| `scope_coverage_proven` | `True` | 请求时间窗有覆盖证明；`None` = 证明状态未知<br>Coverage proven for the requested window; `None` = unknown |
| `results_exhausted` | `True` | 分页已翻完<br>Pagination exhausted |
| `cap_has_more` | `False` | 触到总量上限且还有没取的；**`True` 是失败，`None` 也是失败（上限状态未知）**<br>Cap reached with items omitted; **`True` is a fail, and `None` is also a fail (cap state unknown)** |

为什么不用一个 `complete: bool`？因为「没到 EOF」「解析报错」「时间窗没盖住」「没翻完页」「触到上限」是**五种不同的缺口**，Agent 据此才能给出不同的降级说法。

Why not a single `complete: bool`? Because "no EOF", "parse errors", "uncovered window", "unfinished paging", and "cap hit" are **five distinct gaps**, and the Agent needs to choose a different downgraded wording for each.

`None` 一律不许被强制转成 `False` 或 `0`。在 `assess()` 里，`None` 会被**保守地降级为该闸门的失败值**，注释写明这是「未知不能证明完整」的选择，**不代表底层状态已被判定为失败**（F7 记录的正是这个词汇不对称；唯一例外是 `cap_has_more=None` 保留独立的 `result_limit_unknown` 标签）。

`None` is never coerced into `False` or `0`. Inside `assess()`, `None` is **conservatively downgraded to that gate's failing value** — the code comments state this is "unknown cannot prove completeness", not a claim that the underlying state was determined (this vocabulary asymmetry is what F7 records; the sole exception is `cap_has_more=None`, which keeps a distinct `result_limit_unknown` basis).

`basis_refs` 是核心护栏：`scope_coverage_proven=True` 时**构造阶段就强制要求非空 `basis_refs`**，所以「光给起止时间就自称覆盖」在结构上不可表达。里面放快照 ID、偏移量、声明范围，不放消息正文。

`basis_refs` is the core guardrail: constructing `EvidenceBundle` with `scope_coverage_proven=True` **requires non-empty `basis_refs`**, making "coverage claimed from bounds alone" structurally inexpressible. References hold snapshot IDs, offsets, and declared ranges — never message bodies.

### `EvidenceAdapter` —— 结构化协议，不要求继承 / Structural protocol, no subclassing

`typing.Protocol` + `@runtime_checkable`：第三方只要实现 `collect_evidence` 方法就满足接口，不必 import 或继承本项目任何基类。注意 `isinstance` **只检查方法存在**，不校验签名和返回类型；行为是否合规由 `conformance.run_standard_suite` 的 32 题来判。

With `typing.Protocol` + `@runtime_checkable`, a third party satisfies the interface simply by implementing `collect_evidence`, without importing or subclassing anything. Note that `isinstance` **checks only that the method exists**, not its signature or return type; behavioral compliance is decided by the 32 cases in `conformance.run_standard_suite`.

### `assess_completeness` / `IntegrityAssessment` —— 固定优先级 + 全缺口清单 / Fixed priority plus full deficiency list

category 按固定顺序取第一个未通过的闸门：`record_errors → source_scan → scope_coverage → result_limit → result_page`。`deficiencies` 是后来增补的 additive 字段，按闸门顺序列出**所有**未满足项，避免高优先级 category 把后面的缺口盖住。本地化标签走 `BasisLabels`，便携的 `completeness_category` 保持稳定。

The category takes the first failing gate in fixed order: `record_errors → source_scan → scope_coverage → result_limit → result_page`. `deficiencies` is an additive field listing **every** unsatisfied gate in gate order, so a high-priority category cannot hide later gaps. Localized wording goes through `BasisLabels`; the portable `completeness_category` stays stable.

### `erc/` —— 不用 LLM 拍脑袋的机械裁判 / Mechanical judgment, no LLM in the loop

- `propositions.py`：命题只有 `EXISTS` / `ABSENT` 两种，且**义务不对称**——说「有」只需 1 条有效见证；说「没有」必须同时满足「覆盖范围已核实 + 查询完整 + 无反例」3 条。把「证明不存在比证明存在难」直接写成了代码。
  Only `EXISTS` / `ABSENT`, with **asymmetric obligations**: "exists" needs 1 valid witness; "absent" requires 3 conditions at once (verified coverage + exhausted query + no counterexample). "Proving absence is harder than proving presence" is encoded directly.
- `evidence.py`：见证要过五条件（引文不越界、引文核实、声明核实、三方字段值一致、快照 ID 对齐）；匹配但没核实的进 `candidates`，**不算见证，也不许据此断言「确定没有」**。
  A witness must pass five checks (quote in bounds, quote verified, claim verified, field/value agreement, snapshot ID match). Unverified matches go into `candidates` — **not witnesses, and never grounds for asserting "definitely absent"**.
- `judge.py`：逐条义务判分后固定顺序归并，`LLM never participates`。
  Scores each obligation and folds them in fixed order; `LLM never participates`.
- `receipt.py`：`verify_receipt` 只查内部自洽，`replay_judgment` 才真正重跑判定；**两者都不等于原始来源核验**。
  `verify_receipt` checks internal consistency only; `replay_judgment` actually reruns the judgment. **Neither equals verification of the original source materials.**

## 4. 一条查询从头到尾的数据流 · End-to-end query flow

以 `get_messages_by_range(chat_id, start_time, end_time)` 为例（对应 `server.py` 约 1635–1680 行）：

For `get_messages_by_range(chat_id, start_time, end_time)` (roughly `server.py` lines 1635–1680):

1. **配置先验 / Config first**：`CHAT_IMPORT_ROOT` + `CHAT_FILE_NAME`（必须解析在根目录内，防越权）、`SOURCE_COVERAGE_START/END`（成对，声明这份导出的覆盖范围）、`CHAT_SOURCE_TIMEZONE`。配置错了不崩启动，只在调用工具时返回结构化提示。
   `CHAT_IMPORT_ROOT` + `CHAT_FILE_NAME` (must resolve inside the root), paired `SOURCE_COVERAGE_START/END` (declared scope of the export), and `CHAT_SOURCE_TIMEZONE`. Bad config does not crash startup; it returns a structured error on tool invocation.
2. **取数与解析 / Fetch & parse**：查 120 秒缓存（文件哈希没变才复用）→ `parsers/registry.py` 读文件头认格式 → 解析器逐条读并记 `ScanReport`（条数、错误数、是否到 EOF、实际观测最早/最晚时间）。
   Check the 120s cache (reuse only when the file hash is unchanged) → detect the format from the file header → parse records and record a `ScanReport` (counts, errors, EOF, observed first/last timestamps).
3. **筛选与分页 / Filter & page**：按半开 `[start, end)` 筛出命中，分页（每页 ≤100、总量 ≤5000），生成带过期时间的游标，算 `has_more` 与 `cap_reached`。
   Filter on half-open `[start, end)`, paginate (≤100 per page, ≤5000 total), issue expiring cursors, and compute `has_more` / `cap_reached`.
4. **覆盖双证明 / Dual coverage proof**：`observed_covers`（实际观测时间范围覆盖请求）**且** `declared_covers`（配置声明范围覆盖请求）同时成立，才有 `time_coverage_proven=True`。**读到 EOF 不等于时间窗完整**。
   `observed_covers` **AND** `declared_covers` must both hold for `time_coverage_proven=True`. **Reaching EOF does not imply a complete time window.**
5. **判定 / Assess**：`_classify_parse_errors` 把解析错误分成本区间内 / 区间外 / 区间未知，只把前两者计入；连同 `eof_reached`、`time_coverage_proven`、`not has_more`、`cap_reached` 和一组本地 `BasisLabels` 一起送进 `assess_completeness`。
   `_classify_parse_errors` splits parse errors into in-scope / out-of-scope / scope-unknown, counting only the first and last; those facts plus `eof_reached`, `time_coverage_proven`, `not has_more`, `cap_reached`, and localized `BasisLabels` go into `assess_completeness`.
6. **返回 / Return**：`messages` + `integrity`（`fetch_status`、`complete_for_requested_scope`、`completeness_category`、`completeness_basis`）+ `failure_reasons`（如 `FILE_TIME_COVERAGE_PARTIAL`）+ `boundary`。
   `messages` + `integrity` (`fetch_status`, `complete_for_requested_scope`, `completeness_category`, `completeness_basis`) + `failure_reasons` (e.g. `FILE_TIME_COVERAGE_PARTIAL`) + `boundary`.

**一个容易看错的地方 / A common misreading**：主链路 `server.py` 是**直接调用 `assess_completeness`**，并不经过 `ChatExportAdapter`。`evidence_adapters/` 里的三个适配器是把同一套事实搬进 `EvidenceBundle` 的可移植参考实现，通过 `run_standard_suite`（32 题）证明「第三方只凭公开契约也能做出等价判定」。两者共用同一个判定核心，是同一套设计的两种接入形态，不是两条各自为政的链路。

The main path in `server.py` calls `assess_completeness` **directly** — it does not go through `ChatExportAdapter`. The three adapters in `evidence_adapters/` are portable reference implementations that map the same kind of facts into `EvidenceBundle`, proving via `run_standard_suite` (32 cases) that a third party can reach an equivalent judgment from the public contract alone. Both share one assessment core; they are two entry shapes of the same design, not two independent pipelines.

## 5. 明确不做什么（边界清单）· Explicit non-goals

- **不解密、不读客户端数据库、不联网读聊天。** QQ `.bak` / `nt_msg.db` 的解密发生在用户自选的外部工具里；本插件收到的只是明文导出文件。
  **No decryption, no reading client databases, no network reads of chats.** Decrypting QQ `.bak` / `nt_msg.db` happens in an external tool chosen by the user; the plugin receives only plaintext exports.
- **通过 conformance ≠ 来源真实已核验。** 一致性测试验证的是适配器遵守契约，不独立确认导出侧材料是否完整；研究报告统一带 `verification_scope: internal_consistency_only`。
  **Passing conformance ≠ source materials verified.** Conformance checks contract adherence, not whether source-side materials are complete; research reports carry `verification_scope: internal_consistency_only`.
- **不给无清单的开放检索造覆盖证明。** 互联网搜索、随手丢的杂乱文件留不下清单、序号、行数、水位线，契约给不了 `COMPLETE`，诚实答案是 `None` / 降级结论；但**有确定文档清单的 Top-K 检索**（见 `validation/rag-fts5/`）可以诚实报告不完整，不能一概排除 RAG。
  **No fabricated coverage for open, unmanifested retrieval.** Web search and arbitrary loose files leave no manifest, sequence, row count, or watermark, so the contract cannot grant `COMPLETE`; the honest answer is `None` / a downgraded conclusion. **Top-K retrieval over a fixed document manifest** (see `validation/rag-fts5/`) can honestly report incompleteness, so RAG is not categorically excluded.
- **不靠多数表决消解冲突。** 多来源冲突必须保留来源、字段、对立值或覆盖区间；高权威来源只能给出带依据的优先报告，不能抹掉原冲突；未知谱系不算独立。
  **No majority vote to resolve conflicts.** Multi-source conflicts must retain the sources, field, and opposing values or coverage intervals; a higher-authority source yields only a qualified preferred report and never erases the original conflict; unknown lineage is not independence.
- **协议冻结期不改 wire schema、不 bump 版本。** 实验与验证层代码不进正式包接口。
  **No wire-schema changes and no version bumps during the protocol freeze.** Experimental and validation code does not enter the published package API.

### 什么时候不该用 · When not to use this

这套规则有明确的适用前提，不该被当成「让 AI 变诚实」的万能开关：

This design has explicit preconditions; it is not a general "make AI honest" switch:

| 场景 · Case | 为什么不该用 · Why |
| --- | --- |
| 错报「没有」代价很低，或只需要快速粗筛 · False "absent" is cheap, or you only need a quick rough scan | 五闸门与 ABSENT 的严格义务是为了压低漏报代价；代价低时不值得付这套复杂度 · The five gates and strict ABSENT obligations exist to suppress misses; when misses are cheap, the complexity is not worth it |
| 无清单、无边界的开放检索 · Open retrieval with no manifest or boundary | 留不下「预期应收」，无法证明覆盖，只能诚实返回 `None` · No "expected" side to reconcile against, so coverage cannot be proven and the honest answer is `None` |
| 要证明来源真实、未被篡改或人工已批准 · Proving source authenticity, tamper-freedom, or human approval | 收据只证明内部自洽与可复算，不证明上游材料可信；`satisfied` 也不是放行令牌 · Receipts prove internal consistency and replayability, not upstream authenticity; `satisfied` is not an authorization token |
| 要判趋势、数量上下界、复合命题或正则匹配 · Trend, bounded counts, compound propositions, or regex | P0 只支持 `EXISTS` / `ABSENT` 与 `exact_field` 匹配，其余属未实现方向 · P0 supports only `EXISTS` / `ABSENT` with `exact_field` matching; the rest are unimplemented |

## 6. 建议的读码顺序 · Suggested reading order

1. [PROTOCOL.md](../PROTOCOL.md) — 两包关系与公开文档索引 / two-package relationship and public doc index
2. [contract.py](../packages/evidence-mcp/src/evidence_mcp/contract.py) — 公开契约与铁律（278 行）/ public contract and iron rules (278 lines)
3. [completeness.py](../packages/evidence-mcp/src/evidence_mcp/completeness.py) — 五闸门判定与 `deficiencies` / five-gate decision and `deficiencies`
4. [chat_export.py](../src/chat_audit_mcp/evidence_adapters/chat_export.py) — 带逐行「为什么」注解的参考适配器 / reference adapter annotated with per-line "why"
5. `server.py` 1635–1680 行 — 主链路如何算出五个闸门事实 / how the main path computes the five gate facts
6. [conformance.py](../packages/evidence-mcp/src/evidence_mcp/conformance.py) — 32 题考卷，看「什么算合规」/ the 32-case suite defining compliance
7. `erc/` — `propositions.py` → `evidence.py` → `judge.py` → `receipt.py`
