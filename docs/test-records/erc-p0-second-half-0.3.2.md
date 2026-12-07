# 2026-12-06 ERC P0 后半：审查优化版落地

范围：`erc/adapter.py`、`erc/receipt.py`、`erc/judge.py`、`erc/models.py`、
`docs/erc.schema.json`、`tests/erc/` 分层测试。契约源：`docs/erc-p0-plan.md` §7。
工作区版本仍是 **0.3.2**（未 bump）；ERC 文件均未 commit。

## 按审查意见改掉的三处关键设计

1. **三摘要分离**：`input_digest`（数据/声明/证据快照内容）、`execution_fingerprint`
   （再加五个版本）、`receipt_digest`（完整收据）。规则版本变化不再污染 `input_digest`。
2. **校验收据 ≠ 重放判定**：`verify_receipt()` 只查内部一致；`replay_judgment()` 通过
   注入 snapshot loader 取回固定输入、核对摘要、再以版本匹配的 judge 重跑并比较。
   快照缺失 / 内容不符 / 旧 judge 不可用 → `not_replayable` + 具体原因。
3. **测试分层**：8 命题语义向量 + 证据专项 + 适配/收据专项；regex 单独测，不拿
   “值不相关”冒充 regex 向量。

## 五门适配的保守原则

- 以仓库真实 `IntegrityAssessment` / `CompletenessCategory` / `FetchStatus` 为准，不改旧 API。
- `COMPLETE` 不等于 `verified`；只有 `pagination_exhausted=True`、`parse_errors=0`、
  非空 `basis_refs`、`verified_range` 落在 query range 内，才允许 `verified`。
- 截断 / 分页未穷尽 / 结果上限 / 解析错误按真实 category 分别留痕为 gap；
  可修复性无来源信息时 `repairability=unknown`，不猜。

## 验证（助手环境，2026-12-06）

- ERC 分层全量：`python -m unittest tests.erc.test_models tests.erc.test_core
  tests.erc.test_vectors tests.erc.test_validation tests.erc.test_adapter
  tests.erc.test_receipt tests.erc.test_schema` → **Ran 82 tests / OK**
- 全量 `unittest discover` 仍被外部安全策略拦截（返回注入声明），未重试、未绕道。
- 旧模型与判定核心的 58 个测试在模型扩展后复跑仍 OK；新增 24 个覆盖后半能力。

## 诚实边界

- `input_digest` 基于协议 `to_dict()` 的 P0 规范 JSON，**不宣称跨语言兼容**。
- `input_digest` 只识别输入变化，不证明来源真实性；`verify_receipt` 只证明内部一致，
  不等于重放成功。
- 适配层缺信息一律降级；旧报告无法证明 ABSENT 所需的覆盖与查询完整性。
- 用户本地全量基线待跑；在跑出结果前不得写成“全量通过”。
