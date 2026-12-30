---
name: evidence-bounded-claims
description: 证据约束型结论（EBC）工作流。当 Agent 基于检索/查询结果（尤其是 evidence-mcp 或 chat-audit-mcp 的五闸门完整性判定、ERC 结论判定）准备断言「存在 / 不存在 / 没有记录 / 已收齐」，或需要审查一份结论的证据边界时使用。强制先核对「预期应收 vs 实际收到」与可核对痕迹，禁止把 unknown、失败、缺口或零命中升级为「不存在」。Use when asserting existence or absence from retrieval results, interpreting evidence-mcp / chat-audit-mcp completeness verdicts, or auditing whether a claim is bounded by complete evidence.
agent_created: true
---

# 证据约束型结论（Evidence-Bounded Claims）

## 用途

把「凭这份证据，最多有资格说什么」变成可执行的回答纪律：先查证据收齐没有，再决定措辞，最后附上别人能复核的痕迹。核心规则只有一条：**零结果不自动支持 ABSENT（不存在），unknown 永不升级为 verified（已证实）**。

本技能是 `evidence-mcp`（独立证据约束协议库）与 `chat-audit-mcp`（其参考适配器）的使用说明；也可作为通用方法论用于其他有明确数据源与清单的检索场景。

## 一、先判适用边界

在核对任何字段之前，先确认场景是否适用；不适用时直接说明限制，不要套用本流程背书。

| 场景 | 是否适用 | 理由 |
|---|---|---|
| 有明确数据源与可核对清单的受控检索（导出聊天记录、日志、数据库某区间、带清单的 RAG Top-K） | 适用 | 能定义「预期应收」，可核对覆盖是否完整 |
| 无清单的开放检索（全网搜索、开放世界 RAG、任意 Agent 工具输出） | 不适用 | 无法定义「预期应收」，不能证明覆盖完整 |
| 要证明来源真实性、内容未被篡改 | 不适用 | 完整性判定不等于来源真实性证明 |
| 要作为授权放行、合规签发依据 | 不适用 | 本流程只约束结论措辞，不承载授权决策 |

## 二、核对「预期应收 vs 实际收到」

不要只看命中条数。依次核对以下四项，缺一项就不得下强结论：

1. **请求边界**：声明范围（起止时间、查询条件、分页与上限）、快照 ID、来源清单。
2. **五闸门**：`source_exhausted`（源读完）、`record_errors`（记录错误数）、`scope_coverage_proven`（范围覆盖已证）、`results_exhausted`（结果取尽）、`cap_has_more`（上限后仍有更多）。`unknown` 保持未知，不填入 False 或 True。
3. **缺口全列表**：`deficiencies`（`evidence-mcp` 0.1.2 起提供）列出所有未满足项；`completeness_basis` 给出主判定依据。不要只看单一原因码就忽略其余缺口。
4. **可核对痕迹**：`basis_refs`（行区间、序号区间、缺口区间、出错行号等）、`declared_start` / `declared_end`、`observed_first` / `observed_last`。核验者须能据此重建扫描过程。

**终态短路**：若结果是 `failed` 或 `denied`，五闸门未评估；此时 `is_truncated=False`、`complete_for_requested_scope=False`、`deficiencies=["failed"|"denied"]`。不要臆测任何闸门值，也不要把 `is_truncated=False` 读成「没有被截断所以完整」。

## 三、按不对称义务措辞

`EXISTS` 与 `ABSENT` 的证明成本不对称：说「存在」只需一条可核对命中；说「不存在」必须证明整个范围已收齐。

| 判定状态 | 允许的说法 | 禁止的说法 |
|---|---|---|
| `complete_for_requested_scope=True` 且命中 0 条 | 「在该请求范围内未发现记录」；仅在范围覆盖已证时可进一步说「该范围内不存在」 | 把局部文件结论扩写成「全平台历史不存在」 |
| `complete_for_requested_scope=False`，命中 0 条 | 「未在该窗口发现记录；证据未收齐，缺口为……」 | 「不存在」「没有发生过」「没有超温」 |
| `fetch_status` 为 `failed` / `denied` / `partial` | 先报失败或缺口，再说明本次无法判断 | 用「查过了，没有」掩盖失败 |
| 命中 > 0 且 `cap_has_more=True` | 「已发现 N 条，达到结果上限，可能还有更多」 | 「共 N 条」「全部结果如下」 |
| 来源覆盖只到导出文件边缘 | 明确写出「源文件覆盖，不代表平台全量历史覆盖」 | 不加限定的「全量」 |

## 四、交付时附可核对痕迹清单

每次基于证据下结论，输出包含四项：

1. **请求范围**：时间/条件/上限与快照 ID。
2. **判定**：`fetch_status` / `complete_for_requested_scope` / `completeness_basis` / `deficiencies`。
3. **结论与措辞边界**：结论本身 + 一句「只能说到哪一步」。
4. **可核对痕迹**：`basis_refs` 摘要（区间、缺口、出错行号），让第三方能复核。

## 五、区分「结构通过」与「语义诚实」

- 一致性套件 `32/32`（如 Gate B 结构一致性标准）只证明结构契约通过，**不证明门映射诚实，更不是外部来源真实性证明**。对外措辞须写「通过结构一致性套件（32/32）；门映射诚实性由随附说明自述」。
- `verify_receipt` 仅校验收据内部一致；`replay_judgment` 仅做版本匹配下的重放。两者都不是来源真实证明。
- `unknown` 不升级为 `verified`；`verified` 指「可核对输入在规则下成立」，不是独立审计。

## 参考

- 具体措辞正例与反例：`references/phrasing-examples.md`
- 项目文档（若本地存在该仓库）：`docs/ARCHITECTURE.md`、`docs/completeness.md`、`packages/evidence-mcp/docs/contract.md`、`PROTOCOL.md`
