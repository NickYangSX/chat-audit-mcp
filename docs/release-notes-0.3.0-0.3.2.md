# chat-audit-mcp 0.3.0 → 0.3.2 / 发布说明

> 别人帮你拿更多数据，我们告诉你手里的数据能不能信。默认 100% 不联网；联网必须显式授权；AI 只贴标签，不替人类批准。
> Others help you fetch more data; we tell you whether the data in your hands can be trusted. Offline by default; network only on explicit grant; AI labels, humans approve.

---

## 中文

### 0.3.0 — 审查官：多源画像 + 代码体检

- **新增第 5 个 MCP 工具 `profile_repository`**（`repo`、可选 `package`、`allow_network=false`）。显式开启才联网，调用结束即撤销授权，`trust_gate` 的契约与错误码不变。
- **事实 / 推断强制分离**：每条非 `insufficient_evidence` 的推断必须引用至少一条 `fetch_status=ok` 的事实；裸结论不可表示。
- **两个采集器**：GitHub（仓库元数据、提交数）与 OSV（CVE 列表），都走 `OutboundRequest(action, target)` 意图抽象——原文不进请求构造，规则引擎只核对 action 是否在白名单。
- **单源失败不拖垮全局**：404 → `no_data`、403 → `rate_limited`，统一落入 `fetch_status`，不向外抛异常；`skipped` 不会被误判成"缺失"。
- **可读融合表**：阈值公开、推断逐条引用事实；缺源只给 `warn` + `insufficient_evidence`，不硬阻断、不给裸判定。
- **代码体检修复 10 个 bug**：采集器补审计与熔断、矛盾推断、坏日期漏报、熔断偷吃配额、10MB 静默截断改为明确报错等；新增 12 条回归测试。
- 17 条多源画像测试；工具 schema 与握手升级为 5 个工具。

### 0.3.1 — 带外确认：中英双语（安全修复，不是美化）

- `chat-audit-keygen` / `chat-audit-confirm` 的每条提示与确认屏全行中英并列。
- **中文摘要仍是签名原文**；英文只是 `reading aid only — not signed`，明确标注，避免译文被误认成签名覆盖的字节。
- 这是安全修复：非中文使用者此前只能在不理解的情况下敲 `approve`——正是带外确认设计要防的盲签。
- `stdout` 仍只输出 proof JSON，`> proof.json` 用法不变；三验链、nonce、fail-closed 逻辑未动。
- 294 条测试通过。

### 0.3.2 — 防删测试（test-only）

- 新增 `test_bilingual_lines_cannot_silently_disappear`，锁定 keygen 提示、确认屏（含 `reading aid only — not signed`）、拒绝路径、错误输出的用户可见英文行。
- **反向验证过**：临时删掉一行英文，测试精确 FAILED 并报出缺失字符串，恢复后无残留 diff。"通过"只证明当前没坏；"删了会红"才证明守卫是真的。
- 295 条测试通过；无运行时代码、工具 schema、判定或签名逻辑变更。

### 诚实边界（请一并阅读）

- `profile_repository` 只给有引用、有界的事实——**不证明仓库安全**。
- 带外签名证明的是**持钥人签了这份决定**，不是"已验证是真人"，更不是自由意志；`consent_verifiable_by_gate=true` 必须伴生 `consent_verification_scope="key_holder_signature"`。
- **未配置 `CHAT_AUDIT_APPROVAL_PUBKEY` 时，C 线等于没开**：默认仍是 Agent 可调用的 approval，闸门只能保证流程未跳步 + 留审计痕。

---

## English

### 0.3.0 — Reviewer: multi-source profile + code review fixes

- **New fifth MCP tool `profile_repository`** (`repo`, optional `package`, `allow_network=false`). Network access is call-scoped and revoked on exit; `trust_gate`'s contract and error codes are untouched.
- **Enforced fact / inference separation**: every non-`insufficient_evidence` inference must cite at least one fact with `fetch_status=ok`. Bare conclusions are not representable.
- **Two fetchers**: GitHub (repo metadata + commit count) and OSV (CVE list), both through the `OutboundRequest(action, target)` intent abstraction — chat content never enters request construction; policy only checks the action against an allowlist.
- **One failing source never sinks the whole profile**: 404 → `no_data`, 403 → `rate_limited`, all folded into `fetch_status` instead of raising; `skipped` is not misreported as missing.
- **Readable fusion table**: public thresholds, every inference cites its facts. A failing source yields `warn` + `insufficient_evidence` — never a hard block, never a bare verdict.
- **10 code-review bugs fixed**: audit and breaker coverage for fetchers, contradictory inferences, stale date handling, breaker consuming rate-limit budget, explicit error on 10MB truncation instead of silent cutting, and more; 12 new regression tests.
- 17 multi-source profiling tests; tool schema and handshake updated to advertise five tools.

### 0.3.1 — Out-of-band approval: bilingual CLI (safety fix, not cosmetic)

- Every prompt and every line of the confirmation screen in `chat-audit-keygen` / `chat-audit-confirm` is now printed in both Chinese and English.
- **The Chinese summary remains the signed text.** The English summary is explicitly labelled **reading aid only — not signed**, so a translation is never mistaken for the bytes covered by the signature.
- This is a safety fix: a non-Chinese speaker could previously only type `approve` without understanding the screen — exactly the blind-signing the out-of-band design exists to prevent.
- `stdout` still carries the proof JSON only, so `> proof.json` keeps working. Three-check verification, nonce replay defence and fail-closed behaviour are untouched.
- 294 tests pass.

### 0.3.2 — Anti-deletion test (test-only)

- Adds `CliTests::test_bilingual_lines_cannot_silently_disappear`, asserting English lines on every user-facing CLI surface: keygen hints, the confirmation screen (including `reading aid only — not signed`), the deny path and error output.
- **Verified in reverse**: temporarily deleting one English line made the test fail with the exact missing string; the file was restored with no residual diff. Passing proves the current state; failing on deletion proves the guard is real.
- 295 tests pass. No runtime code, tool schema, verdict or signature logic changed.

### Honest boundaries (please read alongside)

- `profile_repository` reports cited, bounded evidence — it **does not prove a repository is safe**.
- The out-of-band signature proves **the key holder signed this decision** — not that a verified human was present, and not free will. `consent_verifiable_by_gate=true` must be accompanied by `consent_verification_scope="key_holder_signature"`.
- **Without `CHAT_AUDIT_APPROVAL_PUBKEY` configured, the out-of-band path is effectively off**: approval remains callable by the Agent, and the gate can only guarantee that no step was skipped and that an audit trail exists.
