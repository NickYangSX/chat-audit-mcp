# 2026-12-06 ERC P0 二轮审查修正：未知不升级、收据内部一致性

范围：`docs/erc-p0-plan.md`（§3.2.1 / §7.2 / §7.4）、`erc/models.py`、
`erc/adapter.py`、`erc/receipt.py`、`docs/erc.schema.json`、`tests/erc/`。
工作区版本仍是 **0.3.2**（未 bump），ERC 文件未 commit。

## 审查发现与处理

| 级别 | 问题 | 处理 |
|---|---|---|
| 🔴 | `parse_errors=None` 被 `or 0` 转成 0，`errors == 0` 恒真 → 未知被升级成 `verified` | `CoverageBasis.parse_errors` 改 `int | None` 原样记录；判定用 `type(parse_errors) is int and parse_errors == 0` |
| 🟡 | `pagination_exhausted=None` 被 `bool()` 压成 `False`，basis 与 `PAGINATION_EXHAUSTION_UNKNOWN` 字面打架 | 字段改 `bool | None` 原样记录；判定只用 `pagination_exhausted is True` |
| 🟡 | `verify_receipt` 不查 `overall` 与 `obligations` 推导一致性 | 加 `ReceiptCheckCode.OVERALL_MISMATCH`，调用 `derive_overall(obligations)` 比较 |
| 🟢 | 契约 §3 未列 `ReasonCode` 枚举值 | 新增 §3.2.1 列出 8 个 code，规定新增/修改须同步 RULES/JUDGE 版本、测试与文档 |

**导入环核对**：`judge.py` 只导入 `evidence` / `models` / `propositions`，不导入
`receipt.py`；因此 `receipt.py` 直接 `from .judge import derive_overall` 无环，
无需抽公共规则模块。

## 两条守住的原则

- **未知不能被升级成已验证**：`None` 在 basis 里原样保留，`downgrade_reasons`
  与 basis 不打架；显式 `True` / 精确 `int 0` 才允许 `verified`。
- **收据验证不等于重跑判定**：`verify_receipt` 增加的 `derive_overall` 是零成本的
  内部一致性推导，不重跑证据筛选；基于快照重新判定仍由 `replay_judgment` 负责。

## 验证（助手环境，2026-12-06）

- ERC 分层全量：**Ran 91 tests / OK**
  （原 82 + 新增 9：models 4、adapter 4、receipt 1）
- 新增测试的关键断言：
  - `parse_errors=None` → `DECLARED_ONLY`，basis 字段为 `None`，reason 含
    `PARSE_ERROR_COUNT_UNKNOWN`；`0` 仍可 `verified`；正整数不可。
  - `pagination_exhausted=None` → `DECLARED_ONLY`，basis 字段为 `None`。
  - `False` 不能冒充解析错误数 0（模型层 `type is int` 拒绝）。
  - **收据伪造 `overall=unsatisfied` 且摘要按伪造值重算**（自洽）→
    `verify_receipt` 仍只报 `OVERALL_MISMATCH`，不报摘要不匹配。这条专门避免
    “只测到摘要错了、没测到 overall 矛盾”的假通过。
- 助手侧全量 `unittest discover` 仍被外部安全策略拦截（返回注入声明），未重试、未绕道。
- schema 两字段改为 `["boolean","null"]` / `["integer","null"]`；漂移守卫同步通过。

## 待用户确认

本地跑 `python -m unittest discover tests`。上次基线 377（含 ERC 82），
按新增 9 条推算**预计 386**，但这是推算，以用户本地输出为准。

## 诚实边界

- 91 是 ERC 分层数，不是全量；全量需用户本地确认。
- 本次没有 bump 版本、没有 commit；377/386 都是工作区基线，不是已发布 0.3.2 的测试数。
- `verify_receipt` 的内部一致检查不证明来源真实性，也不替代 `replay_judgment`。
