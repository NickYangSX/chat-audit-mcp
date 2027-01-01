# 协议导航 · Protocol navigation

`evidence-mcp 0.1.2` 的阅读路径。本页只指向已有文档，不复制其内容，也不改变任何验证状态。

Reading path for `evidence-mcp 0.1.2`. This page only points to existing documents; it does not restate them and does not change any validation status.

## 1. Understand — 理解协议是什么

- [packages/evidence-mcp/README.md](packages/evidence-mcp/README.md) — package overview / 包定位、安装与协议概览
- [packages/evidence-mcp/docs/SPEC.md](packages/evidence-mcp/docs/SPEC.md) — protocol specification / 协议规范
- [packages/evidence-mcp/docs/evidence-mcp-protocol.md](packages/evidence-mcp/docs/evidence-mcp-protocol.md) — interface and field guide / 接口与字段说明
- [docs/completeness.md](docs/completeness.md) — implementation notes in the chat context / 聊天场景实现说明

## 2. Implement — 独立实现适配器

- [packages/evidence-mcp/docs/contract.md](packages/evidence-mcp/docs/contract.md) — portable contract: `EvidenceRequest` / `EvidenceBundle` / `EvidenceAdapter` / 便携适配器契约
- [packages/evidence-mcp/docs/evidence-bundle.schema.json](packages/evidence-mcp/docs/evidence-bundle.schema.json) — `EvidenceBundle` JSON Schema
- [packages/evidence-mcp/docs/evidence-mcp.schema.json](packages/evidence-mcp/docs/evidence-mcp.schema.json) — completeness field JSON Schema / 完整性字段 Schema
- [packages/evidence-mcp/docs/erc.schema.json](packages/evidence-mcp/docs/erc.schema.json) — ERC receipt JSON Schema / ERC 收据 Schema
- [validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md](validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) — external implementer task statement (**a task, not the specification itself** / **任务说明，不是规范本身**)

## 3. Verify — 验证实现是否符合规范

- [packages/evidence-mcp/docs/conformance.md](packages/evidence-mcp/docs/conformance.md) — conformance standard and the `run_standard_suite()` entry point / 一致性标准与验收入口
- [docs/development.md](docs/development.md) — how to run tests locally / 本地运行测试的方法

## 4. Evaluate — 查看验证结果

- [validation/README.md](validation/README.md) — Gate A / Gate B / red team index and status / 实验索引与当前状态
- [validation/rag-fts5/README.md](validation/rag-fts5/README.md) — Gate A (complete) / Gate A（已完成）
- [validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md](validation/gate-b/INDEPENDENT_IMPLEMENTER_TASK.md) — Gate B (first external pass recorded; open for additional implementers) / Gate B（首次外部通过已记录；通道持续开放）
- [validation/red-team/README.md](validation/red-team/README.md) — red team (complete): which dishonest adapters are rejected where / 红队（已完成）：哪种不诚实适配器在哪一层被拒绝
- [validation/blind-llm/README.md](validation/blind-llm/README.md) — blind-LLM implementer (run 1 complete, not Gate B): docs-only implementation + ambiguity ledger / 盲实现（第 1 轮完成，非 Gate B）：仅凭文档的实现与歧义台账
- [docs/test-records/README.md](docs/test-records/README.md) — test records and raw output index / 测试记录与原始输出索引

Reference adapters live in `src/chat_audit_mcp/evidence_adapters/`; consult them after your own implementation attempt. / 参考适配器位于 `src/chat_audit_mcp/evidence_adapters/`，供完成自己的实现后对照。

## 当前状态 · Current status

- `evidence-mcp 0.1.2` is published on PyPI; `chat-audit-mcp 0.5.4` is its reference adapter. / `evidence-mcp 0.1.2` 已发布到 PyPI；`chat-audit-mcp 0.5.4` 是其参考适配器。
- Stage 4 Gate B is **complete (first external pass recorded)**: an external implementer who had never seen this repository built a conformant adapter from the public documents alone, PASS 32/32 + 5/5 on 2026-12-29. The channel stays open for additional implementers — see [`validation/gate-b/RUNS.md`](validation/gate-b/RUNS.md). / Stage 4 Gate B **已完成（首次外部通过已记录）**：一位未接触本仓库的外部实现者仅凭公开文档实现了合规适配器，2026-12-29 PASS 32/32 + 5/5。通道持续开放，后续提交记为 Run 2、Run 3——见 [`validation/gate-b/RUNS.md`](validation/gate-b/RUNS.md)。
- `validation/` is development and validation material; it is not part of either published package and adds no runtime dependency. / `validation/` 是开发与验证材料，不属于任何发布包，也不构成运行时依赖。
