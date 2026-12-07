# ERC 交付方式决策（已拍板：方案 A）

状态：**已拍板方案 A —— ERC 继续作为独立库，不接入 MCP 工具面**（2026-12-07，用户决定）。
本轮不改 `server.py`、不改工具 schema、不 bump 版本。日期：2026-12-07。基线：v0.4.0。

## 决定与理由（用户拍板原文要点）

- 当前契约 §4.1 与 v0.4.0 已明确"ERC 不进 MCP 服务层"这一边界；交付决策文档也已记录
  库调用方式下的真实数据切片（解析器 → 快照 → Declaration/Evidence → 判定 → 收据）。
- 此时增加 `judge_evidence` 工具会**扩大已发布接口**，还可能让调用方把 `satisfied`
  **误解成授权放行** —— 判定面与授权面语义混淆的风险，暂时没有足够收益支撑这些成本。
- 因此本轮不动 `server.py` / 工具 schema / 版本号。
- **重新评估条件**：只有出现明确的 MCP-only 用户需求时，再单独评估方案 B 与版本决策。

## 问题

ERC P0 目前以独立 Python 库形态随 `packages/evidence-mcp` 发布（`evidence_mcp.erc`
六个模块、56 个公开符号）。契约 §4.1 明确写"不引入 MCP 服务层改造"。现在要决定：

- **方案 A**：继续保持独立 Python 库，不进 MCP 工具面。
- **方案 B**：接入 `chat-audit-mcp`，新增一个 MCP 工具暴露确定性判定。

两条路都必须满足用户的硬约束：判定保持确定性、不让 LLM 补判、不与 `trust_gate`
的授权语义混合。

## 关键事实（决定分析的边界）

1. **判定面与授权面是两套语义**：
   - ERC 回答"给定声明与证据，命题是否被证成"，输出 `satisfied / unsatisfied /
     indeterminate / partially_satisfied` + 收据；纯函数、零依赖、无网络、无 LLM。
   - `trust_gate` / `resolve_decision` 回答"该不该放行、谁批准的"，输出三态 +
     `decision_token`（一次性、绑定操作、TTL）+ 带外 Ed25519 确认。
   - 前者是**证据充分性**，后者是**操作授权**。二者不可互相推导。
2. **收据不证明真实性**：`input_digest` 不是签名，`verify_receipt()` 只证明协议
   内一致与可重放，`replay_judgment()` 才是重放判定。任何交付方式都不能把收据
   说成"来源真实/未被篡改/真人批准过"。
3. **契约 §4.1 的 P0 边界**：当前明确不做 MCP 服务层改造。改成方案 B 属于扩大
   P0 范围，需要用户显式拍板并更新契约（这是文档改动，不是代码 bug）。
4. **集成层已存在且验证过**：`examples/erc_real_data_slice.py` +
   `tests/test_erc_real_data_slice.py` 已经跑通"解析器 → 固定快照 → Declaration/
   Evidence → 判定 → 收据"，证明 ERC 可被主项目以库方式调用，无需新增工具。

## 方案 A：保持独立库（推荐）

做法：ERC 继续作为 `evidence_mcp.erc`，由调用方（脚本、上层 Agent、其它服务）
自行 import 和编排。

- 优点
  - 零风险：不碰 MCP 工具面，`tool-schemas.json`、5 个工具、契约 §4.1 全部不动。
  - 确定性天然成立：纯函数库，没有工具调用的运行时自由度，LLM 根本进不来。
  - 职责最干净：判定结果只是数据，不会被误读成"闸门放行了"。
  - 已有集成切片证明可用：调用方要走完整链路时照 `erc_real_data_slice.py` 编排即可。
- 代价
  - 只有真正写 Python 的调用方能用；纯 MCP 客户端（只会调工具、不写代码）拿不到 ERC 能力。
  - 用户若想让 Agent"顺手判一下"，需要 Agent 自己产出结构化 Declaration/Evidence，
    这一步若交给 LLM 自由生成输入，存在"把来源声明编成已验证事实"的注入风险——
    但这属于调用方责任，库本身用严格 `from_dict` + 枚举校验挡住了畸形输入。

## 方案 B：接入 MCP（加一个只读工具）

做法：新增只读工具 `judge_evidence(requirement, declaration, evidence) -> receipt`，
只暴露确定性的 `run_judgment + build_receipt + verify_receipt`。

必须守住的隔离（否则不接）：
1. **只吃结构化输入**：requirement/declaration/evidence 全部是 P0 已定义的 dict 契约，
   经 `from_dict` 严格校验；不接受自由文本让 LLM"补一段判定"。
2. **不补判、不改判定**：工具体只调用纯函数，不加任何 LLM 步骤；同一输入必同一输出。
3. **不碰授权语义**：
   - 判定结论（satisfied/indeterminate）**不签发 decision_token**；
   - **不改变** trust_gate 三态；
   - **不触发**任何放行/出网；
   - 工具不读、不写 `trust_gate` 的 decision 状态。
4. **标注为只读 + 无副作用**：沿用 `_READ_ONLY_TOOL_ANNOTATIONS`，在返回收据里
   带 `consent_note` 级别的诚实声明："收据证明协议内一致，不证明来源真实或真人批准"。
5. **同步更新**：`docs/tool-schemas.json`（从 5 → 6 工具）、README 工具表、
   `docs/trust-gate-contract.md` 补一句"判定工具不属于授权面"，契约 §4.1 改写为
   "P0 判定以库形态提供，另以只读工具暴露，不参与授权"。

- 优点
  - 纯 MCP 客户端也能调 ERC 判定，能力真正可达。
  - 判定与授权分离，工具边界清晰，风险可控。
- 代价 / 风险
  - 扩大 P0 范围，动到已发布的 MCP 工具面 —— 需要一次新的版本决策（用户定）。
  - 工具返回必须是 dict（dataclass 需 `to_dict()`），要补 schema 和测试。
  - 最大的现实风险：**用户或 Agent 把"判定 satisfied"误当成"可以放行"**。
    这要求文档与工具描述反复强调"判定 ≠ 授权"，且工具绝不返回任何 token。

## 建议

**倾向方案 A（保持独立库）**，理由：

- 契约 §4.1 当前明确不做服务层改造，方案 A 与已发布的 v0.4.0、契约、测试记录完全一致，
  零回归面。
- 用户给的三条约束（确定性、无 LLM 补判、不混授权语义）在库形态下是**结构性成立**的——
  纯函数库没有途径违反；一旦做成 MCP 工具，这些约束要靠实现纪律和后续审查持续守住，
  长期维护成本更高。
- 集成切片已经证明"库 + 脚本"能走通真实数据全链路，能力并没被埋没。

**若用户要方案 B**，推荐按上面 5 条隔离约束实现一个最小只读工具
`judge_evidence`，并且：判定工具与 `trust_gate` / `resolve_decision` **不共享任何状态**；
工具描述里写明"判定不等于授权，不产生放行 token"；版本由用户拍板（建议 minor 位，
因为新增 public MCP 工具面）。

## 结论记录

- [x] **已选 A —— 保持独立库**。本轮不改 `server.py`、工具 schema、契约 §4.1、版本号。
- [ ] 方案 B 封存：仅当出现明确的 MCP-only 用户需求时，再单独评估工具形态与版本决策。
      届时按上文 5 条隔离约束实现，判定工具不与授权面共享状态。
