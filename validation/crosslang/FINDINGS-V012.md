# Wire v0.2 / evidence-mcp 0.1.2 跨语言重跑报告

## 基准与变化

- Oracle：`evidence-mcp 0.1.2`（`RULES_VERSION = JUDGE_VERSION = 0.1.1`），来自 `NickYangSX/chat-audit-mcp` main 分支（pushedAt 2026-12-30T05:34:33Z），随包归档在 `oracle/evidence_mcp/`。PyPI 仍为 `0.1.0`。
- 相对 Wire v0.1（0.1.0）的唯一 wire 变化：`IntegrityAssessment` 新增必需字段 `deficiencies`（字符串数组，固定门序，终态只列终态失败本身）。
- 判定结论与五闸门语义未变；`SPEC.md` 升级到 Wire v0.2，新增 §3.3 定义 `deficiencies` 固定门序，并明确其与 `completeness_category` 的首命中优先级不同（`source_scan_incomplete` 在 `deficiencies` 中先于 `record_errors`，而 category 中 `record_errors` 优先）。

## 复跑结果

| 语言 | assess (247) | adapter assessment (12) | adapter bundle exact (12) |
|---|---:|---:|---:|
| Python 3.13 | 247/247 | 12/12 | 12/12 |
| TypeScript / Node 22.23.4 | 247/247 | 12/12 | 10/12 |
| Java 21.0.10 | 247/247 | 12/12 | 11/12 |
| C# / .NET 10.0.402 | 247/247 | 12/12 | 11/12 |
| Go 1.27.5 | 247/247 | 12/12 | 11/12 |
| Rust 1.101.0 | 247/247 | 12/12 | 10/12 |
| C / GCC 16.2.0 | 247/247 | 12/12 | 11/12 |
| C++ / G++ 16.2.0 | 247/247 | 12/12 | 11/12 |

- 判定内核：8 × 247 = **1976/1976** 一致。
- 适配器 assessment：8 × 12 = **96/96** 一致。
- 与 0.1.0 版 `report.json` 逐字段对比：除 `oracle` 版本字符串外，`assess_diffs`、`adapter_assessment_diffs`、`adapter_bundle_diffs`、两个类别分布全部相同。新增 `deficiencies` 字段没有引入任何新的跨语言分歧。
- 残留差异仍仅为 `a-06`（`# CAPTURE_ERROR` 时 `scope_coverage_proven` false/null）与 `a-07`（文件缺失时其余闸门模板），属 SPEC §5 开放点；上游 `terminal_matrix()` 与 `contract.md` §Terminal status 已写明终态绕过五闸门，后续若统一终态模板即可收敛。

## 实现来源与复跑

7 份非 Python 实现由 7 个独立子智能体基于 `SPEC.md` 与 `vectors/` 修订（仅在 Wire v0.1 实现基础上补 `deficiencies`），未读取 `oracle/` 或 Python 源码，未联网、未引入第三方 JSON 库；主控以 `harness.py` 统一验收。

```bash
python harness.py
```

`adapters/python/run.sh` 通过 `PYTHONPATH` 指向归档内 `oracle/`，因此无需安装 PyPI 包即可复跑。

## 仍未覆盖

本轮仍是五闸门 + 接收适配器的跨语言验证，未跨语言验证 `erc/`（命题编译、见证五条件、义务裁判、收据与重放）。`receipt.py::_canonical()` 注明「Not a cross-language spec」，ERC 跨语言化需要先约定规范化 JSON 规则。
