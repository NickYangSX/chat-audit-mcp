# 2026-12-07 ERC P0 垂直切片（§7.6 第 7 步收尾）

范围：`docs/erc-p0-plan.md` §4.2 / §7.7、
`packages/evidence-mcp/examples/erc_vertical_slice.py`、
`tests/erc/test_end_to_end.py`。版本仍 **0.3.2**，未 bump / 未 commit。

## 这一步补了什么

契约 §7.6 的第 7 步「旧测试 + 端到端 demo」此前只有计划、没有落地文件。
本次按"契约先行"补齐：

| 文件 | 内容 |
| --- | --- |
| `docs/erc-p0-plan.md` §7.7 | 垂直切片的输入、完整链路、两命题期望、验收断言与信任边界 |
| `docs/erc-p0-plan.md` §4.2 | 对齐实际目录：`normalize.py` 未单拆（并入 models / receipt）、新增 `examples/` 与 `test_end_to_end.py` |
| `examples/erc_vertical_slice.py` | 可运行端到端链路，退出码 0 表示 §5 验收通过 |
| `tests/erc/test_end_to_end.py` | 4 条断言锁 |

链路：`assess_completeness`（`scope_coverage_proven=False` →
`SCOPE_COVERAGE_UNPROVEN`、`fetch_status=PARTIAL`、`is_truncated=True`）
→ `adapt_completeness`（`pagination_exhausted=None`、`parse_errors=None`
原样保留 → `declared_only` / `truncated`）→ `run_judgment` →
`build_receipt` → `verify_receipt` → `replay_judgment`。

同一 declaration + 同一条证据，只换 `proposition`：

| 命题 | 期望 overall | 实测 overall |
| --- | --- | --- |
| `EXISTS`（找 `hello`） | `satisfied` | `satisfied` |
| `ABSENT`（找 `world`） | `indeterminate` | `indeterminate` |

ABSENT 分支里 `COUNTEREXAMPLE_ABSENT` 其实是 `pass`（该证据被 §3.5 筛掉，
不是反例），但 `COVERAGE_VERIFIED` 与 `QUERY_COMPLETE` 都是 `unknown`，
所以整体绝不升格为 `satisfied` —— 这正是 §5 的分水岭。

4 条测试分别锁定：不对称验收、两分支 `verify`/`replay` 与两摘要差异、
未知门槛输入在端到端链路里原样保留、被篡改快照 `not_replayable`
（`INPUT_DIGEST_MISMATCH`）。

## 验证（助手环境，2026-12-07）

- ERC 全部分层：**Ran 95 tests / OK**（原 91 + 新增 4）
- `python packages/evidence-mcp/examples/erc_vertical_slice.py` →
  **EXIT=0**；两分支 `verify=True`、`replay=match`，两份 `input_digest`
  与 `execution_fingerprint` 均不同；降级原因为
  `PAGINATION_EXHAUSTION_UNKNOWN, PARSE_ERROR_COUNT_UNKNOWN,
  QUERY_TRUNCATED, COVERAGE_NOT_PROVEN`。
- 助手侧全量 `unittest discover` 仍被外部安全策略拦截（返回注入声明而非
  测试输出），按规则未重试、未绕道 → **需要用户本地确认**。

## 待用户确认

新增 4 条后，按 386 + 4 推算**预计 390**。这是推算，不是实测结果：

```powershell
cd "C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp"
python -m unittest discover tests
```

## 诚实边界

- 切片证明的是协议内部判定一致与收据可重放；不证明来源真实性、
  不证明数据未被篡改（`input_digest` 不是签名）、不证明真人批准过任何步骤。
- demo 里 ABSENT 命题用了不同的 `match.value`，因此 `requirement` 不同、
  `input_digest` 不同；「同一份数据」指同一 declaration 与同一条证据，
  不是同一份完整输入。契约 §7.7 已写明，不冒充"输入完全相同"。
- 未 bump 版本、未 commit；ERC 相关文件仍未跟踪。
