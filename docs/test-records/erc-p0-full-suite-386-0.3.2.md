# 2026-12-06 ERC P0 全量实测：386 tests / 19.478s / OK

范围：`python -m unittest discover tests`（用户本地 PowerShell，工作区未 commit）。
输出内 UTC 时间戳为 `2026-12-06T16:04:33Z`；用户在本地 2026-12-07 00:04
（GMT+8）贴出，跨了午夜，索引沿用输出日期 12-06。工作区版本仍是
**0.3.2**（未 bump），ERC 文件全部未 commit。

## 命令与结果

```
PS ...\chat-audit-mcp> python -m unittest discover tests
...
----------------------------------------------------------------------
Ran 386 tests in 19.478s

OK
```

## 数量拆分（与上一版 377 对得上）

| 来源 | 条数 |
| --- | --- |
| 已发布 0.3.2 基线 | 295 |
| ERC 前半（models 30 + core 28） | 58 |
| ERC 后半（分层向量 / 适配 / 收据 / schema） | 24 |
| 二轮审查修正（models 4 + adapter 4 + receipt 1） | 9 |
| **合计** | **386** |

377 + 9 = 386，无缺口。这关闭了
[`erc-p0-review-fixes-0.3.2.md`](erc-p0-review-fixes-0.3.2.md) 里
"full suite pending owner" 的待确认项。

## 从输出里提取的运行时证据

- `outcome` / `fetch_status` / `is_truncated` / `continuation_used` 逐条留痕：
  `failed`、`partial` → `complete`（翻页）、`denied`、`complete` 都有对应事件；
  `q_invalid_cursor` 即使 `continuation_used=true` 仍记 `failed`。
- 坏记录以 stderr 注释保留，不静默丢弃：重复 native message ID 改用
  row-scoped ID、时间戳无法解析、JSONL 畸形记录、缺 content/attachments。
- `consent_by=null` → `gate_closed`（默认不联网）；只有 `consent_by=test`
  才出现 `http_status` / `bytes_received`。输出里的 GitHub / OSV / M8ven
  评分与审计事件都是**测试夹具打印的 stdout**，不是本次真的发起外发请求。
- 403 被分别识别为 `rate_limited` / `provider_denied`，404 为 `no_data`，
  503 为 `http_error`，三者不混；`gate_closed` 事件 `bytes_received=0`。
- CLI 三态与退出码：`block → 2`、`pass → 0`、`warn → 1`；
  `--warn-threshold >= --pass-threshold` 报参数错误。CLI 页脚显示
  `chat-audit-trust 0.3.2`，与工作区版本一致。
- 报告渲染：`complete_for_requested_scope=True/False` 两种导出都产出 HTML。
- 所有 tool_call 事件 `processing_mode=local_read_only`、
  `plugin_network_requests=0`、`message_bodies_persisted=false`。

## 诚实边界

- **386 是工作区基线，不是已发布 0.3.2 的测试数**：ERC 全部文件仍未
  commit / 未 tag / 未 push，README 的 295 / 0.3.2 口径对已发布版本仍准确。
- 原始输出由用户直接贴在会话里，**未落盘 `raw/`**，不假装存过。
- `gate_closed` 只能证明默认配置不出站；独立证明需要 OS 防火墙/沙箱抓包。
- 本记录写成后不回改；之后的运行另建文件。
