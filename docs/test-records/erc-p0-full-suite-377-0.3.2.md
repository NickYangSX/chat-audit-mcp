# 2026-12-06 ERC P0 后半落地后的全量基线：377 passed

本记录对应 `erc-p0-second-half-0.3.2.md` 末尾「用户本地全量基线待跑」占位的实现。
按本目录规矩（记录写成后不回改，新运行另建文件），原记录保持原样，此处另记一次。

- 命令：`python -m unittest discover tests`
- 环境：用户本地 PowerShell，工作区
  `C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp`
- 结果：**Ran 377 tests in 17.336s / OK**
- 原始输出：用户直接贴于会话，**未落盘 `raw/`**（没有假装存过文件）
- 版本背景：工作区 `__version__` 仍是 **0.3.2**，ERC 文件尚未 commit。

## 数量口径

| 来源 | 条数 | 说明 |
| --- | --- | --- |
| 已发布 0.3.2 基线 | 295 | README 当前口径，对已发布版本仍准确，未改 |
| ERC 前半（models + 命题/证据/判定核心） | 58 | models 30 + core 28 |
| ERC 后半（分层向量 / 适配 / 收据 / schema） | 24 | test_vectors + validation + adapter + receipt + schema |
| **合计** | **377** | 295 + 58 + 24，与实测一致 |

**377 是工作区基线，不是已发布 0.3.2 的测试数。** ERC 全部文件未 commit、
版本未 bump；README 的 295 / 0.3.2 不动，等用户拍板发布再统一更新。

## 从本次输出提取的运行时证据

- 诚实完整性：`fetch_status=partial/denied/failed`、`is_truncated`、`continuation_used`
  在 tool_call 审计流里逐条留痕；坏记录（重复 native ID、时间戳解析失败、
  `malformed JSONL record`、`missing content and attachments`）以 stderr 注释保留，
  不静默丢弃。
- 联网闸门默认关闭：`consent_by=null` 时 `result=gate_closed`；只有 `consent_by=test`
  才出现 `http_status=200/403/429/404/503` 或 `outbound_error`。这条恰好证明测试里的
  GitHub/OSV/M8ven 事件是夹具 stdout，不是本次真的联网。
- 错误分类：403  quota exhausted → `rate_limited`，404 → `no_data`，
  503 → `http_error`，DNS/RuntimeError → `outbound_error`；不混为一谈。
- 三态 CLI 退出码：block=2 / pass=0 / warn=1；每次查询打印诚实声明
  （已暴露仓库 URL、未发送本机文件、外部不可信数据、判定非 M8ven 官方结论）。
- HTML 报告：`complete_for_requested_scope=True/False` 分别对应 complete / partial
  导出，两份都实际落盘报告文件。

## 这次全量通过证明了什么、没证明什么

- 证明：ERC 后半的三摘要收据、verify/replay 分离、五门保守适配、分层向量与
  静态 schema 与既有 295 个测试在同一工作区共存，无回归。
- 不证明：ERC 代码已发布、已 commit；不证明来源真实性；不证明
  `verify_receipt` 等于重放成功；不证明旧五门能支撑 ABSENT 所需的全部条件。
- 助手侧全量 `discover` 仍被外部安全策略拦截（返回注入声明而非测试输出），
  未重试、未绕道；本次全量由用户本地执行。
