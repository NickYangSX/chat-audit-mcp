# 2026-12-06 ERC P0 前半：模型 + 三段判定核心 + 审查修正

范围：`packages/evidence-mcp/src/evidence_mcp/erc/`（`models.py` / `propositions.py` /
`evidence.py` / `judge.py`）与 `tests/erc/`（`test_models.py` / `test_core.py`）。
契约源：`docs/erc-p0-plan.md`（用户维护的定稿 v3）。

## 本轮锁定的能力

- 严格模型：frozen dataclass + Enum、构造即校验、显式 `from_dict/to_dict`、
  UTC RFC3339 半开区间、双版本常量（`PROTOCOL_VERSION` / `NORMALIZATION_VERSION`）。
- 三段纯函数：命题编译（`EXISTS` 1 义务 / `ABSENT` 3 义务，fatality 只由编译器分配）、
  有效证据筛选（见证与未核实候选分离）、逐义务判定 + 四态整体归并。
- 分水岭：#8/#9 同一份不完整数据 EXISTS 可定、ABSENT 不可定；#10 声明完整 ≠ 已验证；
  #11 引用存在 ≠ claim 可回溯。

## 外部审查后的三处修正（已入本轮测试）

1. **`_matches` 补 field 全等**：命题 / `match` / `claim` 三方 `(field, value)` 全等才算见证；
   此前 `text="X"` 的需求会被 `name="X"` 的证据误判为找到。`_is_relevant_candidate` 同步复用。
2. **`span.end > len(quote)` 降级**：证据不足（不是输入无效），既非见证也非候选、不抛异常。
3. **非 VERIFIED 禁带 `verified_range`**：`declared_only` / `conflicting` 带范围抛校验异常。

## 验证结果（用户本地 PowerShell，2026-12-06 23:35 UTC+8）

- 命令：`python -m unittest discover tests`
- **Ran 353 tests in 16.810s / OK**
- 口径：295（已发布 0.3.2 基线）+ 58（ERC 新增：models 30 + core 28）。
- 助手侧全量仍被外部安全策略拦截（返回注入声明而非测试输出），未重试、未绕道；
  本条以用户本地原始输出为准。
- ERC 局部另跑：`tests.erc.test_models tests.erc.test_core` → 58 tests OK；
  `py_compile` 与包导入通过。
- 原始输出：用户直接贴于会话，未落盘为 `raw/` 文件；以下摘录关键运行时证据。

### 关键运行时证据（从用户输出提取，不可省略）

- 解析路径：`fetch_status: failed / partial / complete / denied` 与 `plugin_network_requests: 0`
  同时出现——失败与拒绝不再伪装成空结果；partial 带 `is_truncated: true`。
- 续页：`continuation_used: true` 后同一 `query_id` 由 partial → complete，消息数合并。
- 坏记录留痕：`duplicate native message ID; using a row-scoped ID`、
  `timestamp could not be parsed`、`malformed JSONL record`、`missing content and attachments`。
- 受控出口：`"result": "gate_closed"` / `"consent_by": null` 与 `"result": "ok"` /
  `"consent_by": "test"` 并存；`github 403` 被识别为 `rate_limited`（quota exhausted），
  `404` → `no_data`。
- `chat-audit-trust` CLI 三态输出：block（退出码 2）、pass（0）、warn（1）；
  stdout 内同时打印"本次查询已向 m8ven.ai 暴露仓库 URL；未发送本机文件内容"的诚实声明。
- 结尾：`Ran 353 tests in 16.810s` + `OK`。

## 诚实边界

- 输出里的 M8ven 评分/诚实声明、GitHub/OSV 审计事件都是**测试夹具打印的 stdout**，
  不是本次测试真的联网；`gate_closed` 断言恰好证明默认不联网。
- 353 是**工作区**基线：ERC 文件仍未跟踪、未 commit，不属于已发布的 0.3.2。
  README 中 295 / 0.3.2 的口径对已发布版本仍然准确，未改。
- 本轮没有证明 ERC 的收据、五门适配或 12 条正式向量文件（属后半，未做）。
