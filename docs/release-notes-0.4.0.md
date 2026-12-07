> 别人帮你拿更多数据，我们告诉你手里的数据能不能信。默认 100% 不联网；联网必须显式授权；AI 只贴标签，不替人类批准。
> Others help you fetch more data; we tell you whether the data in your hands can be trusted. Offline by default; network only on explicit grant; AI labels, humans approve.

## 中文

### 0.4.0 — 证据需求契约（ERC）P0：新增判断引擎

- **为什么是 0.4.0 而不是 0.3.3**：ERC 是一套全新的确定性判断引擎，带来新的 public API 面（`evidence_mcp.erc` 六个模块 + 一批新类型），不是修 bug。0.3.x 的补丁位装不下这个量级的特性，因此走 minor 位。
- **新公开 API（六模块）**：`models`（严格冻结 dataclass + Enum：`EvidenceRequirement`、`EvidenceDeclaration`、`EvidenceObject`、`Obligation`、`JudgmentReceipt`、`Match`、`Claim`、`Gap`、`ReasonCode` 等）、`propositions`（`EXISTS` / `ABSENT` 义务编译）、`evidence`（证人筛选）、`judge`（义务求值 + 整体推导）、`adapter`（保守五门完整性适配）、`receipt`（三摘要收据 + 受控重放）。
- **测试锁定的行为保证**：
  - `EXISTS` 与 `ABSENT` 不对称：同一声明 + 同一条证据，`EXISTS` 得到 `satisfied`，覆盖范围未证实时 `ABSENT` 仍是 `indeterminate`。
  - 未知保持未知：`pagination_exhausted=None` / `parse_errors=None` 原样保留；只有 `pagination_exhausted is True` 且 `parse_errors` 是真正的 `int == 0` 才能到 `verified`——绝不把静默当已验证。
  - 匹配同时核对 field 与 value（evidence.match 与 claim 两侧），字段不对的「值相等」被拒绝。
  - `span.end > len(quote)` 的证据降级为无效，不算证人/候选也不抛异常；非 VERIFIED 却带 `verified_range` 的输入视为非法。
  - 收据含三个独立摘要（`input_digest`、`execution_fingerprint`、`receipt_digest`）；`verify_receipt()` 额外从义务重推 `overall`，矛盾则 `OVERALL_MISMATCH`；`verify_receipt()` 与 `replay_judgment()` 是两套 API——校验收据不等于重放判定；被篡改的快照 `not_replayable` fail-closed。
  - 可运行垂直切片（退出码 0）+ 4 条端到端断言，锁定两分支的 verify/replay 一致与未知输入原样保留。
- **390 条测试通过**：295 已发布基线 + 58 ERC 前半 + 24 ERC 后半 + 9 二轮修正 + 4 垂直切片；CI 在 Python 3.11 / 3.12 / 3.13 全绿。

### 范围边界（请一并阅读）

- ERC P0 **没有接进 MCP server**：没有新增工具、没有改 prompt，`trust_gate` / `resolve_decision` 的三态判定与闸门逻辑均未改动。
- 收据证明的是协议内部一致性与可重放性；**不证明来源真实性、不证明数据未被篡改、不证明真人批准过任何步骤**。

## English

### 0.4.0 — Evidence Requirement Contract (ERC) P0: a new judgment engine

- **Why 0.4.0 and not 0.3.3**: ERC is a brand-new deterministic judgment engine with a new public API surface (six modules under `evidence_mcp.erc` plus a family of new types). It is not a bug fix. A patch number cannot carry a feature of this size, so this takes the minor version.
- **New public API (six modules)**: `models` (strict frozen dataclasses + Enums: `EvidenceRequirement`, `EvidenceDeclaration`, `EvidenceObject`, `Obligation`, `JudgmentReceipt`, `Match`, `Claim`, `Gap`, `ReasonCode`, ...), `propositions` (`EXISTS` / `ABSENT` obligation compiler), `evidence` (witness screening), `judge` (obligation evaluation + overall derivation), `adapter` (conservative five-gate completeness adapter), `receipt` (three-digest receipts + controlled replay).
- **Behaviour locked by tests**:
  - `EXISTS` and `ABSENT` are not symmetric: the same declaration plus the same evidence satisfies `EXISTS` but leaves `ABSENT` `indeterminate` when coverage is unproven.
  - Unknown stays unknown: `pagination_exhausted=None` and `parse_errors=None` are preserved as `None`; only `pagination_exhausted is True` together with `parse_errors` being an actual `int == 0` can reach `verified` — silence is never upgraded to verified.
  - Match checks field **and** value on both the evidence match and the claim; a value match on the wrong field is rejected.
  - Evidence with `span.end > len(quote)` is downgraded to invalid (not counted as witness or candidate, no exception); non-VERIFIED evidence carrying `verified_range` is rejected as illegal input.
  - Receipts carry three separate digests (`input_digest`, `execution_fingerprint`, `receipt_digest`). `verify_receipt()` additionally re-derives `overall` from obligations and fails `OVERALL_MISMATCH` on contradiction. `verify_receipt()` and `replay_judgment()` are distinct APIs — verifying a receipt is not replaying the judgment. Tampered snapshots fail closed as `not_replayable`.
  - A runnable vertical slice (exit 0) and 4 end-to-end acceptance tests lock verify/replay agreement on both branches and unknown-input preservation.
- **390 tests pass**: 295 released baseline + 58 ERC first half + 24 ERC second half + 9 second-review fixes + 4 vertical slice. CI green on Python 3.11 / 3.12 / 3.13.

### Scope and honest boundaries (please read alongside)

- ERC P0 is **not wired into the MCP server**: no new tool, no prompt change; `trust_gate` / `resolve_decision` verdicts and the gate logic are unchanged.
- Receipts prove protocol-internal consistency and replayability; they **do not prove source authenticity, data integrity, or that a human approved anything**.
