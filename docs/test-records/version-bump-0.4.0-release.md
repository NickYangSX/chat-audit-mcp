# 2026-12-07 版本 bump 与发布：0.3.2 → 0.4.0

## 决策与理由（用户拍板）

ERC P0 是**新增判断引擎**：新的 public API 面（`evidence_mcp.erc` 六个模块，
`EvidenceRequirement` / `EvidenceObject` / `Obligation` / `JudgmentReceipt` /
`ReasonCode` 等新类型），不是修 bug。`0.3.x` 是补丁位，装不下这个量级的特性，
因此取 minor 位 0.4.0。版本由用户决定，AI 只执行改动，不自行选号。

## 顺序（用户指定）

1. **先让 CI 跑 390**：ERC 提交 `3d903d5` 的 CI run #74（`2026-12-07T00:16Z`）
   在 Python 3.11 / 3.12 / 3.13 上 "Run unit tests" 步骤全部 success。
   诚实标注：GitHub 公开 API 只给到 step 级结论，**未从日志正文抓到
   "Ran 390 tests" 字面行**；390 这个数字来自用户本地贴出的
   `python -m unittest discover tests` 输出（`Ran 390 tests in 18.606s / OK`，
   时间戳 `2026-12-07T00:06:35Z`～`00:06:54Z`）。CI 与该输出是同一 commit、
   同一条命令，故视为同一套测试在同一份代码上全绿。
2. **全绿后 bump + tag**：见下。
3. **用户授权 push main + tag**（不可逆发布动作，先在会话内确认）。

## 改动（4 个文件）

| 文件 | 改动 |
| --- | --- |
| `src/chat_audit_mcp/__init__.py` | `__version__` `0.3.2` → `0.4.0`（唯一版本源，hatch 动态读取） |
| `README.md` | 中英两处 "当前版本 / Current version" 标记 → `0.4.0` |
| `docs/tool-schemas.json` | `$id` → `urn:chat-audit-mcp:tool-schemas:0.4.0` |
| `CHANGELOG.md` | 新增 `0.4.0 — 2026-12-07` 条目：新 API 面、行为保证、390 拆分、范围边界 |

`PYTHONPATH=src python -c "from chat_audit_mcp import __version__"` → `0.4.0`。
除测试记录与 CHANGELOG 历史条目外，源码/文档中无残留 `0.3.2` 字面量。

## Git 与发布结果

| 项 | 值 |
| --- | --- |
| bump commit | `576e2eb` `chore: bump version to 0.4.0 for ERC P0 release` |
| tag | `v0.4.0`（指向 `576e2eb`） |
| 远端 | `origin/main` 与 `refs/tags/v0.4.0` 均指向 `576e2eb` |
| 工作区 | 干净，`main...origin/main` 无 ahead/behind |
| Tests (main) run `47722188646` | completed / **success** |
| Tests (tag v0.4.0) run `47722199497` | completed / **success** |
| Publish to PyPI run `47722199581` | completed / **success** |
| PyPI 0.4.0 | wheel + sdist 已上传（`2026-12-07T00:25:16Z` / `00:25:17Z`） |

`publish.yml` 的发布闸门全部通过：tag 版本 `0.4.0` 与 `__init__.py` 一致、
发布前 `python -m unittest discover tests` 全绿、build 成功、Trusted
Publishing（OIDC，无 token 入库）完成。

## 诚实边界

- **PyPI 索引传播延迟**：写入本记录时 `pypi.org/pypi/chat-audit-mcp/json`
  的 `info.version` 仍显示 `0.3.2`，而版本专属端点
  `/pypi/chat-audit-mcp/0.4.0/json` 已返回 `0.4.0` 及两个制品。这是索引
  缓存传播窗口，不是发布失败；以版本专属端点与 CI success 为准。
- **CI 未直接报出 390**：理由见上，不把 step 级 success 冒充成读到的测试数。
- **bump 前后 CI 的代码差异**：run #74（前置全绿）跑的是 `3d903d5`，
  bump 后的 `576e2eb` 只改版本号/文档/CHANGELOG，不改任何测试逻辑；
  且 tag 触发的 Tests 与 publish 前测试都在 `576e2eb` 上重跑过并全绿。
- **ERC P0 未接 MCP server**：本次发布包含 `evidence_mcp.erc` 库 API，
  但 `chat-audit-mcp` 的工具面/promp 未新增，判定三态与闸门未变。
- 本记录写成后不回改；PyPI 索引最终一致性的复核若发生，另建记录。
