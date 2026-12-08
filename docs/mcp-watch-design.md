# M8ven 周检（方向二）设计定案 — v1

> 状态：已实现，待人工复核；分支 `feature/m8ven-watch`，未 push，未改 MCP 工具面，未 bump 版本（仍 0.4.1）。

## 1. 范围（做什么 / 不做什么）

**做**：显式 watchlist → 串行受控查询 M8ven → 写 GitHub Job Summary → 尽力而为的状态快照。
**不做**：不扩 MCP 工具面、不加新出网端点、不改包内代码、不建 Issue（只产出草稿正文供人工决定）、不替操作者放行。

**v1 唯一的跨次比较项**：当前数值 `score` 与最近有效基线的差值。`grade` 和 `verdict` 仅作为当前结果的上下文展示/缓存，不比较其跨次变化，也不单独触发提示；若要纳入，需另行调整范围与测试。

## 2. 网络与预算（对应修正 1）

实测代码事实：`gate.py` 默认 deny；`policy.default_guard()` = 3 次/分钟 + 20 次/天；
`M8venClient` 默认用这个 guard，且默认 gate 关闭。所以：

- **不需要 `pip install -e "."`**：脚本把 `src` 加入 `sys.path`，依赖链（`m8ven` + `network/*`）全为标准库；装项目只会额外拉进 `mcp` / `tzdata` / `cryptography` 这三个本流程不用的包。workflow 已移除该步骤。
- 脚本用 `--allow-network` 显式 `open_gate(consent_by="cli:--allow-network")`，`finally` 里 `close_gate()`。
- `--min-interval` 默认 **21 秒**（> 60/3），串行，无并发、无隐式重试。
- 5 目标 × 最多 3 调用 = 15 次/周，留 5 次余量；超过 `20-2=18` 次预估直接拒绝启动。
- 每次失败按错误码记入报告，不中断整轮；`RateLimitExceeded` / `CircuitOpenError` / `GateClosedError` 都当 `unavailable`。
- 工作流 `timeout-minutes: 10`：15 次 × 21s ≈ 5.25 分钟，留足余量。

## 3. 签名来源（对应修正 2）

查证 M8ven 官方文档 `https://m8ven.ai/docs/mcp-api`：

- `GET /api/mcp/verify?url=...&signature=...` 的 `signature` 是 *Optional HMAC signature to verify against the stored record*。
- **带 key 的 `/score` 响应才有 `signature` 字段**（与 `code_hash`、`verified_at` 并列）；匿名响应没有。
- `/score/history` 的结构是 `summary.{point_count, read_point_count, trend}` + `points[]`，points 需要 key。

因此 v1 的规则：

1. 冷启动（无缓存签名）→ **不调用 verify**，只 score，报告写 `no_baseline：无签名基线，未调用 verify（不是验证失败）`。
2. 只有上一次 keyed score 真正返回的 `signature` 才进状态文件，下一次才传给 verify。
3. **`code_hash` 永远不当签名**：测试 `test_code_hash_is_not_a_signature` 锁定。
4. `verify` 结果只读 `valid` / `state`，且 `state` 必须属于 `verified|code_changed|unknown`；`code_changed` 是信息提示。

### 3.1 严格解析规则（复核后收紧）

复核发现三处会把无效数据当成有效结果的判定问题，已收紧：

- **history**：`summary.trend`、`point_count`、`read_point_count`、`points[]`（每行必须是对象）全部是必要字段。任一缺失或类型错误 → `missing_fields`，趋势一律 `unknown`，绝不显示为 `stable`。`points: [1, 2]` 不再被当作有效数组。`read_point_count < 2` 仍按文档记 `unknown`。
- **verify**：只有 `valid is True` 才采用 `state`。`{"valid": false, "state": "verified"}` 这类矛盾降为 `unknown` 并在报告记「字段矛盾」。`valid` 缺失 / 类型错误、state 不在白名单，同样降为 `unknown`。
- **score**：`score` 必须是**有限数值**（拒绝 NaN / ±Infinity / 字符串 / bool）。没有有效数值的响应 `status=unavailable`，`fetch_status` 记 `partial`（或 `unavailable`），不会误报「持平」；grade/verdict/signature 仍会被提取，避免一次坏响应抹掉已有验证基线。

## 4. 状态缓存（对应修正 3）

Actions Cache 只当尽力而为的存储，不当数据库：

- 状态文件 `schema_version: 1`，每个目标存 `target`（规范化 URL）、`updated_at_utc`、`score`、`grade`、`verdict`、`signature`；其中只有 `score` 参与跨次比较，`grade` / `verdict` 仅作上下文快照。
- **不存 API key，不存 findings，不存任何 provider 自由文本**（`test_saved_state_has_no_key_or_findings` 锁定）。
- cache key 带 `run_id`（`mcp-watch-state-v1-<run_id>`）+ `restore-keys: mcp-watch-state-v1-`：每轮保存新项、下轮恢复最近一项。旧项由 GitHub 自然淘汰；接受这一代价。
- 缺失 / JSON 损坏 / schema 不符 / 目标不存在 / 超过 `BASELINE_MAX_AGE_DAYS=14` / 时间戳在未来 → 一律 **没有比较基线**，不推断评分稳定。
- 本轮 score 失败时保留上次基线，不用失败值覆盖（`test_failed_score_keeps_prior_baseline`）。

## 5. history 解析（对应修正 4）

在脚本内独立实现 `parse_history()`，不改包内 `_extract_history_rows()`：

- 只接受 `summary` 为对象、`points` 为数组；`trend` 必须属于 `improving|declining|stable|unknown`，否则 `unknown`。
- `read_point_count < 2` → `unknown`（与 M8ven 文档一致：少于两次读码读数不判定趋势）。
- 空 `points` → `unknown` + `no readings in period`。
- 缺字段 / 错类型 → `missing_fields`，trend `unknown`；请求失败 → `unavailable`，trend `unknown`。
- **任何失败路径都不显示"无变化 / stable"**，报告统一写 `unknown/unavailable（请求失败，不可当作无变化）`。

### 5.1 真实 payload 核查（2026-12-07）

用 M8ven 官方文档 + 一次真实匿名请求核对，结论：

- **匿名** `/api/mcp/score/history?url=...&days=7` 实际返回
  `{"github_url", "days", "trend", "depth", "upgrade"}`，**没有 `summary`，也没有 `points`**（文档：无 key 时"only answers which way the readings are going"）。
- **带 key** 的结构才是 `summary.{point_count, read_point_count, trend, ...}` + `points[]`；文档示例的 point 字段是 `verified_at` / `commit_sha` / `code_read` / `grade`（含省略字段），**没有 `verdict`**。
- v1 的 `parse_history()` **不读取 point 内部字段**，只要求每行是对象；因此不存在"某个点缺 verdict 就被判失败"的问题。包内 `m8ven.py:161` 的 `BAD_RESPONSE` 是 HTTP/JSON 解析错误码，与 watch 的 `missing_fields` 不是同一层状态。
- 于是匿名 depth 下 history 必然 `missing_fields` → 报告 `unknown/unavailable（字段缺失，不可当作无变化）`。**顶层 `trend` 不采信**：缺 `read_point_count` 支撑，把匿名简报升级成"稳定"结论就是臆测。这是"全必检 + 不臆测"的预期行为，不是缺陷；若将来要支持匿名趋势，须单独设计并评审。

### 5.2 v1 监控范围（用户拍板）

**v1 只比较数值 `score`。** 状态快照里虽然存了 `grade` / `verdict`，但报告不呈现它们从上次到本次的变化，**「等级/判定降级」不是 v1 的监控项**。这是明确的范围边界，不是遗漏：要做就需要单独设计字段缺失/无效时的呈现规则，成本与本轮不符。若将来要补，另立议题并单独评审。

## 6. 报告与告警语义（对应修正 5）

- `--dry-run` 仍写 Job Summary，但不写状态、不写 Issue 草稿。
- 外部文本经 `md_safe()`：去控制字符、截断、转义 Markdown 与尖括号（测试注入 `javascript:` 链接被转义）。
- `code_changed` → `仅信息提示，不代表安全结论`；`declining` → `建议人工复核，非安全结论`。
- 报告不出现"不安全 / unsafe"字样（连否定句也避开，测试锁定）。
- Issue 只产出 `render_issue_body()` 草稿，首行注明"本流程不自动创建 Issue"。
- **退出码**：Job Summary 总是先写完；出现意外异常（完整异常文本经脱敏后记入报告）或**所有目标都取数失败**时返回 3，避免 Actions 在毫无数据时显示绿勾。部分目标失败仍返回 0 并在报告里如实标注。
- 固定诚实披露：暴露了仓库 URL、数据不可信、缓存不是稳定性证明、无人批准、决定权在操作者。

## 7. GitHub 调度（对应补充说明）

- `schedule` **只在默认分支触发**，当前默认分支是 `main`。workflow 已随 PR #12 合入 `main`（merge `5b9c882`，2026-12-07 13:10Z），cron `17 3 * * 1` 自合入起生效（每周一 03:17 UTC / 北京时间 11:17）。
- `workflow_dispatch` 的前提是 workflow 文件已存在于**默认分支**——不是只 push 功能分支就够。操作者已于 2026-12-07 在 `main` 上通过 `gh workflow run ... --ref main -f dry_run=true` 真实触发多次：前几次因 `M8VEN_API_KEY` 无效返回 401（`AUTH_REQUIRED`），退出码 3 且 Summary 仍完整写出，失败路径按设计工作；更新 secret 后 run `47834156233`（13:46Z）**success**，成功路径也在真实 CI 验证。
- 助手侧没有 `gh`/token，无法自行触发；本地的 54 条单元测试、版本锁定测试与人工核对只是等价验证，不能替代上面的真实调度。成功 run 的具体 Summary 正文助手侧未取到，因此 keyed depth 的 `signature` / `points` 字段仍属「未逐字核对」，见测试记录。
- watchlist 用普通规范化 GitHub URL / `owner/repo`，一行一条；`<copilot-ref ...>` 之类展示标记会被 `normalize_target()` 拒绝。

## 8. 测试与验证

`python -m unittest tests.test_mcp_watch` → **55 passed**（本地 Python 3.13）。记录见 `docs/test-records/mcp-watch-2026-12-07.md`。

`actions/cache` 的 restore/save 已从 `@v4`（node20，运行时报警告）升到 `@v6`（v6.1.0，子 action 声明 node24），由 `test_cache_sub_actions_stay_on_node24_major` 锁定，防止退回 v4 重新引入 Node 20 deprecated 警告。该警告不影响功能，属非必要清理；升级后需一次新 run 才能在 Actions 页确认警告消失。

## 9. 已知代价 / 边界

- M8ven 数据是否真实、趋势是否"对"，本项目不证明；只证明流程未跳步、来源被标注、失败被如实记录。
- 无 API key 时走 anonymous depth：无签名、无 history points，报告会明确说"没有比较基线 / unknown"。
- Actions Cache 可能被逐出；它是状态提示，不是审计账本。
- token / proof / 带外人类批准属于信任闸门那条主线，本 watch 流程不涉及，也不宣称。
