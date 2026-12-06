# Trust Gate Contract（v0.1.7 已实现）

> 状态：**v0.1.7 已实现**，代码在 `src/chat_audit_mcp/trust_gate.py`，通过 MCP 工具
> `trust_gate` 与 `resolve_decision` 暴露。
> 验证：`tests/test_trust_gate.py`（49 个测试，覆盖 I1–I10）与
> `tests/test_out_of_band_approval.py`（24 个测试，覆盖 I11 及证明链边界），
> 记录见 `docs/test-records/trust-gate-0.1.7.md`、`docs/test-records/out-of-band-approval-0.1.7.md`。
>
> **实现边界（诚实声明，三条都必须读）**：
> 1. elicitation 处理器由宿主注入；当前 stdio 宿主未注入，因此**默认运行路径是降级
>    转述**（`verbatim_present=false`）。I4 只对被注入的 handler 成立。
> 2. **降级路径下，这个硬闸退化为"Agent 自证自批"。** `resolve_decision` 是 MCP 工具，
>    而 MCP 工具只有 Agent 能调，人类无法直接调用。Agent 若自行 `resolve_decision
>    (approve)`，就能拿到 token。所以 token 约束的是**流程不可跳步 + 留下审计痕**，
>    不是"Agent 无法自作主张"。**能约束后者的只有 elicitation。**
> 3. 因此每条结果都带 `consent_provenance` 与 `consent_verifiable_by_gate`。
>    任何一方（含我们自己的下游）都不得把 `human_approved=true` 读成"真人已签字"。
>
> 设计信条（建议写入 README）：**prompt 是建议，token 才是闸门；闸门即代理。**
> 补充信条：**代理能约束流程，不能自证真人——说清这条，闸门才不是安慰剂。**

---

## 0. 为什么需要这份契约

现有 `chat-audit-trust` 只是一个 CLI：它输出 pass / warn / block 和退出码，然后结束。
Agent 接入外部数据时**根本不经过它**——它可以被完全绕过。这不是"闸门"，是"仅供参考的体检报告"。

本契约要把它从"体检报告"升级为"闸门 + 代理"：Agent 不再直连外部工具，
所有外部访问都必须穿过 gate；gate 判定为 block 时**物理上无法推进**，直到人类确认。

---

## 1. 角色与信任边界

| 角色 | 能做什么 | 不能做什么 |
|---|---|---|
| **Agent** | 调用 `trust_gate`；把 `human_brief` 转述给人类（降级路径）；持有降级路径的 `decision_token`；**代人类调用 `resolve_decision`** | 直连外部工具；自行签发 token（只能触发签发流程）；修改 `human_brief` 字段 |
| **Gate** | 三态判定；代理转发外部请求；签发/验证 `decision_token`；产出 `human_brief`；标注 `consent_provenance` | 代替人类做批准决定；在 block 未批准前代发请求；**证明批准来自真人** |
| **Human** | 批准 / 拒绝 / 查看详情；在 elicitation 表单上真按按钮 | 直接调用 MCP 工具（协议上只有 Agent 能调）；绕过 gate 直连外部工具 |
| **External Source** | 只响应来自 gate 的出站请求 | 接受 Agent 直连（凭据层面就不给它） |

**关键边界一：Agent 从不持有外部源的直连凭据。** 凭据只在 gate 进程内存里，egress 层只允许 gate 出站。

**关键边界二（v0.1.7 修正）：降级路径的"人类批准"不可由 gate 证明。**
`resolve_decision` 是 MCP 工具 → 只有 Agent 能调 → 人类按钮实际上要**经 Agent 转发**。
因此降级路径下 gate 能保证的是"没有批准动作就没有 token，且该动作必留审计痕"，
**不能保证"这个动作是真人发起的"**。契约不把这条藏起来，用 `consent_provenance` 显式标出。

---

## 2. 三态与状态机

### 2.1 三态

| 判定 | 含义 | 默认动作 |
|---|---|---|
| `pass` | 来源可信，无风险项 | 代发，带 `trust_label: pass` |
| `warn` | 来源存在可记录的风险项（grade C / yellow / warn 项） | 代发，带 `trust_label: warn` + **强制警告前缀要求** |
| `block` | 高危（fail 项 / grade D·F / score < 60 / 上游 red） | **不代发**，进入 `awaiting_human` |

### 2.2 状态机

```
evaluated_pass ──► 已代发 ──► 返回 ok
evaluated_warn ──► 已代发 ──► 返回 ok + trust_label(warn)
evaluated_block ──► awaiting_human ──┬── 人类批准 ──► 签发 token ──► 已代发 ──► 返回 ok
                                      ├── 人类拒绝 ──► 返回 denied（human_rejected）
                                      └── TTL 到期 ──► 返回 expired（需重新发起）
```

**不变量：`awaiting_human` 状态下，`decision_token` 恒为 `null`，且不存在任何可用于代发的有效凭证。**

---

## 3. `decision_token`

### 3.1 签发时机（精确化）

> 更准确的说法不是"Agent 手里没有 token"，而是"**block 态下 Agent 拿不到 token**"。

- **唯一签发者**：gate 的 `resolve_decision` 处理路径（即"人类确认回调"）。
- **签发 = 确认同一个动作**：token 与这次人类批准所对应的 `decision_id`、`operation`、`params_hash` 三者绑定。
- **批准前**：token 恒为 `null`。
- **批准后**：只有降级路径才把 token 返回给 Agent（见 4.2）；elicitation 路径 token 在 gate 内流转，Agent 仍不可见。
- **谁在批准，必须标注**：签发结果的 `consent_provenance` 只有两个合法值
  （`agent_callable_tool` / `host_elicitation_handler`），且 `consent_verifiable_by_gate`
  恒为 `false`。token 证明"流程走完并有审计痕"，不证明"真人按了按钮"（见第 1 节边界二）。

### 3.1.1 续读复用批准快照（v0.1.7 修正）

resume 调用**不重新查询来源**，直接复用 `decision` 里缓存的 `verdict_obj`。

理由：人类批准的是**当时看到的那份 block 判定**。若 resume 重新评估，而源在此期间
从 F 变 A，返回值就会用一个更宽松的新判定**替换**人类批准过的严格判定——批准被稀释
且无人察觉。因此：

- 首次调用（block）已完成唯一一次出站并持有数据，resume 只**解锁交付**，不产生第二次出站；
- 返回值必须带 `verdict_source: "decision_snapshot"`，披露"这是批准时的判定"；
- 快照缺失时 **fail-closed**（`DECISION_NOT_FOUND`），不得回退到重新查询。

### 3.2 结构

| 字段 | 说明 |
|---|---|
| `decision_id` | 本次人类决策的标识 |
| `operation` | 被批准的操作（如 `fetch_url` / `search` / `m8ven_score`） |
| `params_hash` | 被批准参数的规范化哈希（防止"批 A 干 B"） |
| `issued_at` / `expires_at` | 签发与过期时间（TTL 建议 300s） |
| `nonce` | 一次性随机数，防重放 |
| `signature` | gate 用进程内密钥对上述字段的 HMAC；token 本身对 Agent 不透明 |

### 3.3 校验（fail-closed）

任一条件不满足即拒绝，**不降级放行**：
- token 缺失 / 签名不符 / 已过期 / nonce 已用过
- `operation` 或 `params_hash` 与当前请求不一致
- `decision_id` 不存在或对应决策并非"批准"

---

## 4. Gate 即代理（本契约的根）

### 4.1 为什么必须代理

如果 Agent 拿着 token 去调**第三方工具**，第三方不认识你的 token——闸门形同虚设。
所以 token 能生效的唯一前提是：**gate 同时是那个"代发者"**。
Agent 不直接调外部工具，只调 `trust_gate`；gate 验 token 通过后才代发到外部工具。

**这条不成立，第 3 节全部悬空。** 闸门与代理是同一层，不能拆开。

### 4.2 两种执行模式

#### 模式 A：elicitation 可用（硬保证）

```
Agent ──► trust_gate(operation, params)
            │
            ├─ pass/warn ──► gate 代发 ──► 返回 ok + trust_label
            │
            └─ block ──► gate 发起 MCP elicitation（客户端渲染表单）
                           ├─ 人类批准 ──► gate 内部签发 token ──► 内部代发 ──► 返回 ok + human_approved=true
                           └─ 人类拒绝 ──► 返回 denied（human_rejected）
```

- **Agent 全程只调一次 gate，且不持有 token。**
- `human_brief` 由客户端表单渲染，**不经过 LLM 文本生成**——这是"不改写"的唯一物理保证。

#### 模式 B：无 elicitation（降级，软约束）

```
Agent ──► trust_gate(operation, params)
            └─ block ──► 返回 { status: "awaiting_human", decision_id, decision_token: null,
                                human_brief: { ..., verbatim_present: false },
                                consent_provenance: "agent_callable_tool" }

Agent（代人类）──► resolve_decision(decision_id, "approve")
            └─ 返回 { decision_token, consent_provenance: "agent_callable_tool",
                      consent_verifiable_by_gate: false, consent_note }

Agent ──► trust_gate(operation, params, decision_token)
            └─ gate 验 token（绑定校验）──► 解锁首次调用已取回的结果
                （不重新出站；返回 verdict_source: "decision_snapshot"）
```

- Agent 需要**二次调用**并显式携带 token。
- 此模式下 `human_brief` 由 Agent 转述给人类，**必然经过 LLM**，只能尽力保真（见 5.2）。
- **此模式下 `resolve_decision` 的调用者是 Agent，不是 Human。** 图中特意把箭头标成
  "Agent（代人类）"，因为人类没有直接调用 MCP 工具的能力。所谓"硬闸"在此模式下
  只能拦住**跳过批准步骤**，拦不住**Agent 自己批准**。这是本契约最需要被记住的一句。

### 4.3 凭据隔离（物理可验，非自报）

- 外部源凭据只存在于 gate 进程内存，不进入 Agent 上下文、不写入日志、不回传。
- egress 层只允许 gate 进程的出站；Agent 侧无任何可用出口。
- 验收方式：在隔离环境中运行，断言"除 gate 外零出站"。

---

## 5. `human_brief` 与"不改写"的物理边界

### 5.1 结构（gate 产出，固定字段）

```json
{
  "level": "block",
  "headline": "高危险来源，已暂停代发，等待你确认",
  "risk_items": [
    { "code": "GRADE_F", "detail": "上游评级 F", "severity": "high" }
  ],
  "source": { "operation": "m8ven_score", "target": "https://m8ven.ai/..." },
  "suggested_actions": ["approve_once", "deny", "view_details"],
  "verbatim_present": true,
  "delivery": "elicitation"
}
```

### 5.2 两条路径的诚实标签

| 路径 | `delivery` | `verbatim_present` | 追加字段 | 保证强度 |
|---|---|---|---|---|
| elicitation | `"elicitation"` | `true` | — | **硬保证**：不经过 LLM |
| 降级转述 | `"agent_relay"` | `false` | `relay_disclaimer: "此转述由 Agent 生成，可能有出入；以 canonical 版本为准"` | **软约束**：尽力保真 |

**不得假装降级路径锁住了。** `verbatim_present: false` 是契约的一部分，不是可选装饰。

### 5.3 `consent_provenance`：同意来源的诚实标注

| 路径 | `consent_provenance` | `consent_verifiable_by_gate` | 真实含义 |
|---|---|---|---|
| elicitation（handler 已注入） | `host_elicitation_handler` | `false` | 表单由客户端渲染、不经 LLM；但 handler 由宿主提供，宿主不诚实则无法察觉 |
| 降级转述 | `agent_callable_tool` | `false` | token 由**可被 Agent 调用**的工具签发；证明流程与审计，不证明真人 |
| 未批准（`awaiting_human`） | 取决于配置的校验器 | `false` | 尚未产生任何 token |
| 带外签名（`CHAT_AUDIT_APPROVAL_PUBKEY` 已配置且 proof 通过） | `out_of_band_signature` | `true` | gate 数学验证了「已登记私钥签了这份载荷」；**不等于**「核实了某个真人」 |

> **禁止的写法**：`consent_provenance: "human_approved"`、`"mcp:resolve_decision"`、
> 或任何暗示"已核实真人"的字符串。gate 没有能力核实，就不许这么写。
>
> **为什么 `host_elicitation_handler` 也标 `false`**：宿主若注入一个自动 approve 的
> handler，gate 无从分辨。它比降级强在"不经过 LLM 文本生成"，但不构成密码学证明。

### 5.4 同意的作用域：call-scoped 与 process-scoped（v0.1.7 修正）

网络闸门的同意分两种作用域，语义不同且不可混用：

| 作用域 | 谁触发 | 覆盖范围 | 实现 |
|---|---|---|---|
| process-scoped | 人类在**进程启动前/时**设的 CLI `--allow-network` 或 `CHAT_AUDIT_NETWORK_GATE=open` | 本进程所有出站 | `open_gate()` |
| call-scoped | MCP 调用传 `allow_network=true` | **仅这一次代理调用**；调用结束（含异常）即撤销 | `call_scoped_grant()` |

> 历史 bug：v0.1.7 之前 `trust_gate(allow_network=true)` 走的是 `open_gate()`（进程级），
> 导致**同意一次 = 同意整个进程后续所有出站**，而测试名却写着 `for_one_call`。修正后
> MCP 路径一律用 call-scoped grant，`gate_state().reason` 会如实标注当前作用域。
> `allow_network=true` **不等价于** CLI `--allow-network`：前者只授权本次调用，后者授权整个进程。

---

## 6. `trust_label`：warn 的数据层强制

v0.1 拍板策略：**warn 放行 + 强制声明**（warn 也停机会把"人机协同"退化为"人机摩擦"，用户最终会关掉它，等于废弃硬闸）。

"声明"不走 prompt 老路，做成**数据层注入**：

```json
{
  "trust_label": {
    "level": "warn",
    "source_verdict": "yellow",
    "score": 65,
    "require_warning_prefix": true,
    "label_text": "⚠ 来源可信度 warn：上游评级 yellow，score 65"
  }
}
```

- 我方下游工具（`summarize_chat_range` prompt 等）**硬性要求**：凡引用非 `pass` 来源的消息结论，必须以 `label_text` 作为警告前缀。
- 第三方 Agent 是否遵守无法强制，但**我们自己这条链强制**。

---

## 7. 可配置项

| 环境变量 | 取值 | 默认 | 说明 |
|---|---|---|---|
| `CHAT_AUDIT_TRUST_WARN` | `pass` \| `block` | `pass` | warn 是放行（pass）还是升级为停机（block）。谁想最彻底谁自己切。 |
| `CHAT_AUDIT_TRUST_TTL` | 秒 | `300` | `decision_token` 有效期 |
| `CHAT_AUDIT_TRUST_ELICITATION` | `auto` \| `off` | `auto` | 是否尝试 elicitation；`off` 强制走降级路径（便于测试） |

---

## 8. 错误码

| code | 触发 | retryable |
|---|---|---|
| `TOKEN_MISSING` | 需 token 的请求未携带 | 否（需先 resolve） |
| `TOKEN_EXPIRED` | 超过 TTL | 是（重新发起/重新批准） |
| `TOKEN_MISMATCH` | operation / params_hash / decision_id 不符 | 否（视为越权） |
| `DECISION_NOT_FOUND` | decision_id 不存在，或判定快照缺失 | 否 |
| `HUMAN_DENIED` | 人类拒绝（含 elicitation 表单拒绝） | 否（需重新表达意图） |
| `HUMAN_TIMEOUT` | 等待人类超时 | 是 |
| `GATE_BYPASS_ATTEMPT` | 检测到绕过 gate 的直连尝试 | 否（记安全事件） |
| `INVALID_DECISION_ACTION` | `resolve_decision` 的 action 不是 approve/deny | 否（调用方错误，非"人类拒绝"） |
| `PARAMS_RESERVED_KEY` | `params` 里出现 `target` / `operation` 保留键 | 否（拒绝，防哈希目标与展示目标分叉） |
| `PROOF_REQUIRED` | 已配置审批公钥，approve 却没带 proof | 是（人类签名后重试） |
| `PROOF_INVALID` | 验签失败 / 密钥指纹不符 / 配置了公钥但读不到 | 否（视为越权或配置损坏） |
| `PROOF_MISMATCH` | proof 绑定的 decision/params_hash/verdict_hash/可读摘要与存储的决策不一致 | 否（批 A 不能干 B） |
| `PROOF_REPLAY` | 同一 nonce 的 proof 被重复使用 | 否（记安全事件） |
| `PROOF_EXPIRED` | 确认请求过期 | 是（重新发起并重新确认） |
| `PROOF_MALFORMED` | proof 不是合法 JSON / 缺字段 / 多字段 / 版本不符 | 否 |

**审计原因码（不是抛出的错误，只出现在 `elicitation_degraded` 事件里）**：

| code | reason | 含义 |
|---|---|---|
| `ELICITATION_UNSUPPORTED` | `handler_not_injected` | `mode=auto` 但宿主未注入 handler，静默降级已被显式记录 |
| `ELICITATION_DISABLED` | `mode_off` | 配置强制走降级路径 |

> v0.1.6 里 `ELICITATION_UNSUPPORTED` 是死码（定义了但从不出现）。v0.1.7 把它落到
> 审计事件上——降级本身是一个"必须留痕的诚实事件"，不是静默行为。

---

## 9. 审计

每次决策落一条 JSON（stderr 或审计文件），**不记录 token 明文**：

```json
{
  "event": "trust_decision",
  "decision_id": "d_01JXYZ",
  "operation": "m8ven_score",
  "target": "m8ven",
  "params_hash": "sha256:...",
  "verdict": "block",
  "mono": "elicitation",
  "decision_action": "approve",
  "decided_at": "2026-12-03T12:00:00Z",
  "token_fingerprint": "sha256:ab12cd34",
  "human_brief_delivery": "elicitation",
  "consent_provenance": "host_elicitation_handler",
  "consent_verifiable_by_gate": false
}
```

降级时额外落一条，让"为什么没走硬闸"可事后追查：

```json
{
  "event": "elicitation_degraded",
  "operation": "m8ven_score",
  "target": "acme/tool",
  "code": "ELICITATION_UNSUPPORTED",
  "reason": "handler_not_injected",
  "elicitation_mode": "auto",
  "handler_injected": false,
  "delivery": "agent_relay",
  "consent_verifiable_by_gate": false
}
```

---

## 10. 不变量（实现必须满足，测试必须覆盖）

- **I1**：block 判定后、人类批准前，不存在任何有效 token；gate 拒绝一切未批准状态的代发。
- **I2**：token 与 `(decision_id, operation, params_hash)` 三元绑定，任一不匹配即失效。
- **I3**：外部源凭据只在 gate 进程内存；egress 只允许 gate 出站（隔离环境可验零旁路）。
- **I4**：elicitation 路径下 `human_brief` 不经过 LLM 文本生成。
- **I5**：降级路径的 `human_brief` 必带 `verbatim_present: false` + `relay_disclaimer`。
- **I6**：非 pass 的 `trust_label` 必带 `require_warning_prefix: true`，下游 summarize 必须执行。
- **I7**：fail-closed——token 缺失/过期/不匹配/decision 不存在，一律拒绝，绝不降级放行。
- **I8（v0.1.7）**：resume 必须复用人类批准时的判定快照，不得重新评估后返回更宽松的判定；快照缺失 fail-closed。
- **I9（v0.1.7）**：任何结果与审计记录不得声称"已核实真人同意"；`consent_verifiable_by_gate` 只有在 proof 三验全过时才为 `true`，`consent_provenance` 只取三个合法值（`agent_callable_tool` / `host_elicitation_handler` / `out_of_band_signature`）。
- **I10（v0.1.7）**：`allow_network=true` 的同意是 call-scoped——代理调用结束（含异常）即撤销，不得让下一次调用"继承"上一次的同意；只有启动时的人工同意（CLI/env）才允许 process-scoped。
- **I11（带外签名）**：`consent_verifiable_by_gate=true` 必须同时满足——验签通过、proof 的 `params_hash`/`verdict_hash`/`decision_id`/`nonce` 与 gate 存储的决策逐项一致、人类可读摘要与 gate 将执行的语义逐字一致。任一不满足即 `PROOF_MISMATCH`/`PROOF_INVALID`，且决策保持 `pending`（不得先改状态后验签）。配置公钥后缺 proof 一律 `PROOF_REQUIRED`，**不得**静默退回 `agent_callable`。

---

## 11. 已知代价与风险（诚实声明）

- **gate 成为单点**：gate 不可用则外部访问全断。这是"安全优先"的代价，应显式承认而非隐藏。
- **代理增加延迟**：多一跳，且 block 路径可能等人类数分钟。
- **elicitation 支持度依赖客户端版本**：不支持时自动降级为软约束模式。
- **降级路径的转述失真无法彻底消除**：只能靠 `verbatim_present: false` 声明，不能假装解决了。
- **降级路径的"人类批准"默认不可验证**：`resolve_decision` 可被 Agent 调用，故未配置
  审批公钥时，token 只能保证"流程未跳步 + 有审计痕"。配置 `CHAT_AUDIT_APPROVAL_PUBKEY`
  后走带外签名（第 12.5 节），这条缺陷才被补上；**不配置就仍然等于 Agent 自证自批**，
  这一点不因为代码里有了签名能力而自动改变。
- **带外签名自身给不了的**：持钥人身份、是否自愿、密钥是否被窃、签名时机器是否干净。
  passphrase 加密与文件权限是方案生效的前提（私钥可被 Agent 读取时，整套退化为自签）。
- **本契约未覆盖**：多源画像（GitHub/CVE/维护者身份）、联网搜索的隐私脱敏——属后续独立契约。

---

## 12. 证明边界（诚实声明）

> 本节把 [docs/ideal-alignment-assessment.md](ideal-alignment-assessment.md) 第 4 节的结论
> 落进契约。两条核心理想——隐私罩在屏障里、人机协同——都能被技术**实质兑现**，
> 但都不能被技术**绝对证明**。边界卡在「授权来源」和「自由意志」，这是技术本质边界，
> 不是实现质量问题。契约不把这条藏起来。
>
> 第 12.2 / 12.3 条最初是前瞻性条款，**现已随带外签名（`src/chat_audit_mcp/approval.py`）
> 落地生效**；但只有配置了 `CHAT_AUDIT_APPROVAL_PUBKEY` 的部署才走这条路径，未配置时
> 仍回到 `consent_verifiable_by_gate=false`（I9）。

### 12.1 能证明的 / 不能证明的

| 维度 | 最强声明（技术能给出） | 技术给不了的 |
|---|---|---|
| 隐私 | 原文不在请求构造的输入集合里（结构可验证）；出站只含白名单抽象值 | 授权来源是不是人（无法技术验证）；联网本身的元数据（时间 / 目标 / IP / 频率）任何联网都泄露 |
| 同意 | gate 数学验证「已登记密钥对人类可读语义对应载荷的签名」，且流程未跳步 | 持钥人是谁、是否自由意志（密钥可被盗 / 被胁迫 / 被借走） |

### 12.2 `consent_verifiable_by_gate` 翻 `true` 的强制伴生字段

启用带外签名后，`consent_verifiable_by_gate=true` **必须同时带**：
- `consent_verification_scope: "key_holder_signature"` —— 验证的是「已登记密钥的签名」，**不是**「某个特定真人的自由意志」；
- `consent_note` —— 说明边界：密钥可能被盗 / 被胁迫 / 被共享，密码学证明「密钥签了」不证明「谁按的、是否自愿」。

**禁止的写法**：`consent_verifiable_by_gate: true` 不带 scope / note，或 scope 写成 `"human"` / `"real_person"` 等暗示「已核实真人自由意志」的字符串。gate 验证不到的事，不许声称。

### 12.3 让 `true` 不变成安慰剂的五个钉子

带外签名方案落地时必须**同时**满足（缺一条，`true` 即退化为「数学真、语义假」）：

1. 确认 CLI **不盲签哈希**：解包渲染人类可读语义，载荷除哈希外必须带可读原文字段（operation 名、target、verdict 摘要）；
2. **三验而非一验**：验签 + 验哈希自洽（`verdict_hash` / `params_hash` 确系对应字段哈希）+ 验可读字段与哈希一致；
3. proof 的 nonce 进 `_used_nonces`（Ed25519 是确定性签名，防重放不能靠「签名不同」）；
4. 配公钥后 **fail-closed**：无有效 proof 一律 `PROOF_INVALID`，绝不静默退回 `agent_callable`；
5. passphrase + 文件权限是方案生效前提（Ed25519 只让 gate 不持秘密，**不**让 Agent 拿不到私钥），与签名机制分列，不混入「部署建议」。

### 12.4 绝对证明的代价

若追求「连授权来源和自由意志都锁死」，唯一接近的路径是**完全不联网 + 全程离线人工审批**，代价是放弃联网能力。当前所选方案（白名单架构 + Ed25519）是在「保留联网能力」前提下能给出的最强组合，给的是**可验证的强保证，不是绝对保证**。这条边界写进契约，防止它退化成「数学真、语义假」的安慰剂。

### 12.5 已落地实现与启用方式

| 组件 | 位置 | 作用 |
|---|---|---|
| 密钥生成 | `chat-audit-keygen`（`src/chat_audit_mcp/approval_cli.py`） | Ed25519 密钥对；私钥 PKCS8 + 口令加密 + `0600`，公钥写配置 |
| 人类侧确认 | `chat-audit-confirm` | 解包 `confirmation_request`，渲染操作/目标/判定/风险项，人类确认后签名；**stdout 只输出 proof JSON**，全部人读文本走 stderr |
| 载荷与三验 | `src/chat_audit_mcp/approval.py` | 规范化序列化、`params_hash`/`verdict_hash` 绑定、`assert_bound_to_stored` |
| 校验器 | `AgentCallableVerifier` / `SignatureVerifier` | 可插拔；`TrustGate(approver=...)` 可换实现（未来硬件密钥只换这一层） |

启用：

```bash
chat-audit-keygen --out-dir ~/.chat-audit        # 设口令；私钥留在人类侧
export CHAT_AUDIT_APPROVAL_PUBKEY=~/.chat-audit/approval_ed25519.pub
```

block 时 gate 返回 `confirmation_request`；人类在**独立终端**执行
`chat-audit-confirm --request req.json > proof.json`，Agent 只能把这个文件的内容转交，
无法生成。`resolve_decision(..., proof=...)` 通过三验后才签发 token。

**诚实提示**：`approval_requires_proof: true` 只表示「gate 要求签名」，不表示
「人类真的读了屏幕」。`--yes` 参数会跳过交互确认，它存在的唯一理由是脚本化测试；
在生产流程里用它，等于把 [[UNTRUSTED]] 里那句「你签的是你看懂的东西」自动作废。

---

## 13. 审查官 A 线：多源画像（与闸门解耦）

> 本节描述 `profile_repository` 工具与 `chat_audit_mcp.profile` 包。
> **它不修改本契约 §1–§12 的任何闸门语义**：`trust_gate` 的三态、`decision_token`、
> `consent_provenance`、带外确认三验链全部原样保留。A 线是并列能力，不是闸门的扩展。

### 13.1 为什么并列而不是合并

`trust_gate` 是「单源评分 + 闸门」，语义已经很紧（I1–I11）。多源画像是取证式
聚合，把两类职责塞进一个工具会让闸门契约的边界模糊、也让 `warn` 的含义分裂。
因此 A 线走独立工具 `profile_repository`，共享同一套网络闸门与意图抽象层，
但**不签发 token、不进决策状态机**。

### 13.2 事实与推断的强制分离

- `Fact`（客观观测）只能来自具名源，带 `fetch_status` 与取得时间。
- `Inference`（结论）必须列出支持的 fact key；`validate_inferences` 在结果
  返回前执行，任何空引用、指向缺失 fact、或指向非 `ok` fact 的推断都会被拒。
- 因此「没有事实支撑的结论」在本线不是被劝阻，而是**不可表示**。

### 13.3 不可信输入的收口

两个 fetcher（GitHub / OSV）都满足：

1. 请求只由白名单 action + 格式受约束的 target 构成（`OutboundRequest` 里
   结构上没有聊天正文字段），意图抽象不是脱敏；
2. 响应经 `wrap_untrusted()` 封装后才成为 fact 值；
3. 只提取有界标量 / ID / 计数，**自由文本（commit message、advisory 摘要、
   repo description）一律不进 fact**——它们是攻击者可控的提示注入载体。

### 13.4 失败即证据状态，不是崩溃也不是拦截

`SourceFetchStatus`（`ok`/`rate_limited`/`denied`/`failed`/`no_data`/`skipped`）
描述的是**一次出站请求的健康度**，与 `evidence_mcp.FetchStatus`（本地导出的
完整性）是两个正交概念，不得混用。

任一源失败时：该源产出 `fetch_status != ok` 的 fact，融合层据此产出
`insufficient_evidence` 推断并把整体 `posture` 降为 `warn`。**源不可用不是
仓库有问题的证据**，所以画像线不产生 `block`——拦截是 `trust_gate` 的职责。

### 13.5 同意与额度

`profile_repository` 默认不联网；`allow_network=true` 是 call-scoped 同意，
在调用退出时撤销（与 §5.4 一致）。新端点 `github.commits` 与既有
`osv.query` 都在白名单内，无新增 netloc、无 API key；匿名 GitHub 额度有限，
限额表现统一为 `rate_limited` 而非内部错误。
