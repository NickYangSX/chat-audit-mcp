# 2026-12-05 代码体检：A 线 + 修复项回归审查

审查范围：`src/chat_audit_mcp/profile/`（evidence/github_fetcher/osv_fetcher/fusion）、
`network/policy.py`、`network/egress.py`、`network/gate.py`、`network/audit.py`、
`server.py#profile_repository`、`m8ven.py`（对照基准）。
基线：282 passed（2026-12-04）。本轮 **10 项已修复**（py_compile 通过），
**3 项遗留待做**。全量测试在助手环境被安全策略拦截无法运行，需用户本地复跑验证。

## 已修复（今日）

| # | 位置 | 问题 | 修复 |
|---|------|------|------|
| 1 | `policy.py` `PolicyGuard.allow` | 熔断器 open 时限流配额已被 `try_acquire` 消耗——违背"拒绝请求不消耗配额"原则（上一轮只修了限流器内部两窗口，没管熔断顺序） | 检查顺序重排为 gate → breaker → limiter，熔断拒绝不再烧配额 |
| 2 | 两个 fetcher `_run` | `build_outbound_request` 在 `guard.allow` 之后：target 格式非法（EgressBlockedError）也先烧了一个限流槽 | 请求构造提前到 guard 之前，格式拒绝零配额 |
| 3 | 两个 fetcher | **A 线外发完全绕过审计日志和熔断器**：`m8ven.py` 每次外发写一条 `AuditEvent` + `record_failure/success`，A 线 fetcher 一样没做——外发不可见（违背"每次外发决策一条结构化审计"）、GitHub 连续 5xx 不会打开熔断器 | 补 `_log()` + breaker 反馈，镜像 m8ven 语义：传输错误/5xx/429/坏 JSON 记 failure；401/403/404 不记（不是源健康问题）；200+可解析记 success |
| 4 | `fusion.py` | **SKIPPED 被当"源不可用"**：不传 `package` 的画像恒为 warn + insufficient_evidence——"没请求"≠"失败"（契约 §13.4 只规定源失败降级） | SKIPPED 单列 `skipped_sources`，不再计入 missing、不降 posture |
| 5 | `fusion.py` | **stale + active 矛盾推断**：pushed_at 超 90 天（STALE）而最近提交页满（ACTIVE）会同时输出两个互相矛盾的推断；且 commit_count 单独就能"证明"活跃——弃维护 5 年但有 >100 提交的仓库最近页照样满 | commit-count 推断仅在 meta 证明近期推送时作为**佐证**出现（cited 两个 fact），不再独立成立、不再与 STALE 并存 |
| 6 | `fusion.py` | pushed_at 存在但不可解析时**静默漏报**：无推断、无 missing、posture 照样 pass——违背"静默降级必须留痕" | 计入 missing：`repo_metadata:unparseable_pushed_at`，降 warn |
| 7 | 两个 fetcher | **HTTP 404 归为 FAILED**（"源挂了"），`SourceFetchStatus.NO_DATA` 枚举从未被产生——"仓库不存在"和"GitHub 故障"是两种完全不同的诚实结论 | 404 → NO_DATA（不触发熔断） |
| 8 | `github_fetcher.py` | GitHub 匿名限流实际返回 **403 + `X-RateLimit-Remaining: 0`**（不是 429），被误分类为 DENIED | 识别该组合 → RATE_LIMITED（触发熔断） |
| 9 | `fusion.py` | `by_type = {f.fact_type: f for f in facts}` 后者静默覆盖前者（当前单源单类型属潜伏问题） | `setdefault` 首个胜出 |
| 10 | `github_fetcher.py` `metadata()` | `full_name` 未做标量校验（不可信 payload 可塞嵌套对象进"标量"槽）；`archived` 用 `bool()` 强转——字符串 `"false"` 会变 True | `_as_str` / 新增 `_as_bool`（仅真 JSON bool） |

## 遗留待做（用户自己做）

1. ~~**egress.py 10MB 静默截断**~~ **✅ 2026-12-06 已修**：新增 `_read_capped(read, url)`，
   `read(_MAX_BODY_BYTES + 1)` 超限即抛 `OutboundError`（错误信息只带 host+path，
   不泄露 query）；`fetch_url` / `execute_outbound` 的成功与 HTTPError 两处读取全部改用。
   fetcher 会把 OutboundError 归为 FAILED 并留审计痕。
2. **`evidence.py` NO_DATA 注释更新**：注释写 "200 but the source had no record"，
   现语义是"源无该目标记录（如 404）"。
3. ~~**跑全量测试**~~ **✅ 2026-12-06 用户本地已跑通**：详见下方「验证结果」。

## 验证结果（2026-12-06，用户本地 PowerShell）

- 命令：`cd <项目目录>` → `python --version` → `python -m unittest discover tests`
- **Ran 294 tests in 17.143s / OK**（282 基线 + 新增 12 条回归测试）。
- 环境：用户机器 Python 3.15；助手环境因安全策略拦截无法代跑，非项目问题。
- **原始输出（完整）**：[`raw/0.2.1-review-fixes-and-a-line-unittest.txt`](raw/0.2.1-review-fixes-and-a-line-unittest.txt)
- 结论：本轮 10 项修复 + 2 项遗留全部通过回归，无倒退。

### 从原始输出提取的关键证据（不可省略）

以下不是测试名，是测试实际打印出来的运行时事件——直接证明修复在跑，而不只是代码写了。

**1. A 线审计日志已生效（修复 #3）** —— 每条外发决策都有结构化事件，`consent_by` 可追踪：

```
{"action": "github_repo_metadata", "consent_by": null,  "result": "gate_closed", "detail": "network gate is closed; ..."}
{"action": "github_commits",       "consent_by": "test", "result": "ok", "http_status": 200}
{"action": "github_repo_metadata", "consent_by": "test", "result": "ok", "http_status": 200}
{"action": "osv_vulnerabilities",  "consent_by": "test", "result": "rate_limited", "http_status": 429}
{"action": "osv_vulnerabilities",  "consent_by": "test", "result": "provider_denied", "http_status": 403}
{"action": "osv_vulnerabilities",  "consent_by": "test", "result": "http_error", "http_status": 503}
{"action": "github_repo_metadata", "consent_by": "test", "result": "outbound_error", "detail": "RuntimeError: network down"}
```

**2. 404 不再误判为"源挂了"（修复 #7）** —— GitHub 与 OSV 都产出 `no_data`：

```
{"action": "github_repo_metadata", "result": "no_data", "http_status": 404, "detail": "source has no record for this target"}
{"action": "osv_vulnerabilities",  "result": "no_data", "http_status": 404, "detail": "source has no record for this target"}
```

**3. GitHub 匿名限流 403 正确识别（修复 #8）** —— 有配额头 → `rate_limited`，无配额头 → `provider_denied`（对照组）：

```
{"action": "github_repo_metadata", "result": "provider_denied", "http_status": 403}
{"action": "github_repo_metadata", "result": "rate_limited", "http_status": 403, "detail": "provider rate-limited (403, quota exhausted)"}
```

**4. 解析路径隐私不变量（默认 100% 不联网的机器可读证据）** —— 每条 `tool_call` 事件均含：

```
"plugin_network_requests": 0, "processing_mode": "local_read_only",
"source_file_path_logged": false, "source_file_copied": false,
"temporary_files_created": false, "message_bodies_persisted": false,
"receipt_retention_days": 0
```

**5. 双轨完整性与续读（fetch_status / complete_for_requested_scope）** —— 同一 `query_id` 的 partial → complete 链：

```
q_f16330df...  partial(messages_returned=2, is_truncated=true)
q_f16330df...  complete(continuation_used=true, messages_returned=1, is_truncated=false)
q_fced8309...  partial → partial → complete
q_b666440a...  denied  /  q_invalid_cursor  failed     ← 失败与拒绝也留痕
local:export: complete · 2 messages · complete_for_requested_scope=True
local:export: partial  · 3 messages · complete_for_requested_scope=False
```

**6. 静默降级全部留痕（stderr 元数据）** —— 重复 ID 改行内 ID、坏时间戳、缺正文/附件、坏 JSONL 都有记录：

```
telegram_json record_index=4: duplicate native message ID; using a row-scoped ID
telegram_json record_index=8: message timestamp could not be parsed
qq_csv record_index=5; physical_line=6: timestamp could not be parsed
qq_json record_index=2: missing content and attachments
qq_json record_index=2; physical_line=2: malformed JSONL record
```

**7. CLI 三态判定与诚实声明（退出码 2/0/1）** —— `chat-audit-trust 0.2.1`：

```
20 / F  → ❌ block  退出码 2  （理由：grade 为 F）
89 / B  → ✅ pass   退出码 0  （理由：score 89 >= 80，无 fail 项，无警告）
89 / B  → ⚠️ warn   退出码 1  （理由：grade C 或存在警告项）
每次均声明：已暴露仓库 URL；未发送本机文件内容；分数来自外部不可信 API；
三态判定是本项目规则不是 M8ven 官方结论；判定是建议而非保证。
```

**8. B 线审计纪律基线仍在** —— `m8ven.score` 的 gate_closed / 401 / 404 / 429 / 200 / outbound_error(dns failure) 均逐条留痕；
参数校验拒绝 `--warn-threshold` ≥ `--pass-threshold`。

## 回归测试已落地（2026-12-06）

`tests/test_review_2026_12_05.py` 共 **12 个测试**（FusionRegression 3 + FetcherClassification 4
+ PolicyQuota 1 + FetcherAudit 2 + EgressTruncation 2），py_compile 通过，
并已在用户本地 294 全绿中验证。原清单：

## 建议新增回归测试（防倒退）

- fuse：CVE=SKIPPED → `posture=="pass"` 且 `skipped_sources==["cve_list"]`
- fuse：meta pushed_at 超 90 天 + commits=100 → 推断只有 `maintenance_stale`
- fuse：pushed_at 为乱串 → missing 含 `unparseable_pushed_at`，posture=warn
- fetcher：fake 返回 404 → `NO_DATA`；403 + headers `{"x-ratelimit-remaining":"0"}` → `RATE_LIMITED`
- policy：breaker open 时连续 `allow()`，`limiter.usage()` 不增长
- fetcher：注入 fake AuditLogger，断言每次调用恰好一行事件（含 consent_by）

## 本轮方法论

对照 m8ven.py（B 线基准）逐项核对 A 线 fetcher 的纪律一致性；静态推演全部
现有测试断言；修复后 `py_compile` 四文件通过。
