# 测试记录：网络闸门同意作用域修正（I10）+ 版本号统一收口

- 日期：2026-12-03
- 版本：**0.1.7（未 bump——版本号由项目所有者决定，本次改动不擅自升级）**
- 环境：Windows / Python 3.13.14（`C:\Users\35742\.workbuddy\binaries\python\versions\3.13.12\python.exe`）
- 命令：`python -m unittest discover tests`
- 结果：**181 passed（2.037s）**，0 failures，0 errors
- 原始输出：[raw/0.1.7-gate-scope-unittest.txt](raw/0.1.7-gate-scope-unittest.txt)（31,876 字节，未经编辑）

## 修了什么

### 1. L1 — `open_gate` 进程级同意 → call-scoped grant（不变量 I10）

**问题（用户在上轮审查中指出，属已知遗留）**：`trust_gate(allow_network=true)` 走的是
`network/gate.py::open_gate()`，这是**进程级**同意——一次 `true` 之后，后续调用即使传
`allow_network=false` 也能出站。而测试名却叫 `test_explicit_consent_opens_the_gate_for_one_call`：
文档说一套，行为是另一套。

**修法**：

- `network/gate.py` 新增 `call_scoped_grant(consent_by=...)` 上下文管理器：授权覆盖一个
  `with` 块，块结束（**含异常**）即恢复先前状态。`gate_state().reason` 如实标注作用域
  （`call-scoped consent (one proxy call)` / `explicit operator consent (process-scoped)`）。
- `trust_gate.py::_proxy_source`：闸门已开（CLI/env 启动时同意）则直接代发；否则
  `allow_network=true` 走 call-scoped grant，**同意一次只授权本次代理调用**。
- CLI `--allow-network` 与 `CHAT_AUDIT_NETWORK_GATE=open` 保持进程级不变——那是人类在
  进程启动时给的同意，进程级是诚实的语义。**两种作用域语义分开、文档分开。**

**新增测试（5 个）**：

| 测试 | 断言 |
| --- | --- |
| `test_grant_opens_gate_only_inside_the_block` | grant 只在块内生效，出块即关门 |
| `test_grant_closes_even_when_the_body_raises` | 异常路径也关门（失败的调用不留下开着的门） |
| `test_grant_restores_prior_process_level_consent` | 嵌套时恢复先前的进程级同意 |
| `test_per_call_consent_never_leaks_to_the_next_call` | **核心回归**：第一次 `allow_network=true` 之后，第二次 `allow_network=false` 必须吃 `NETWORK_GATE_CLOSED`，出站次数保持 1 |
| `test_failed_proxy_call_still_closes_the_gate` | provider 中途爆炸 → `GateError` + 闸门关闭 |

其中 `test_per_call_consent_never_leaks_to_the_next_call` 在**旧实现下必失败**（旧实现
第二次调用会静默出站）——这就是本条记录存在的意义。

### 2. L2 — 版本号统一收口

**问题**：同一包内五个地方各写各的版本：`__init__.py=0.1.1`、`report_cli.py=0.1.4`、
`trust_check.py`/`trust_gate.py`/`egress.py`=0.1.7、`pyproject.toml=0.1.7`。审计报告页脚
声称 0.1.4——报告在版本号上撒谎。

**修法**：`src/chat_audit_mcp/__init__.py::__version__` 定为**唯一源**（当前值 0.1.7，
即所有者已定的版本，**不是新定的**）；`report_cli.TOOL_VERSION`、
`trust_check.TOOL_VERSION`、`trust_gate.GATE_VERSION`、`egress._USER_AGENT` 全部改为
import 它；`pyproject.toml` 改为 hatchling 动态版本
（`[tool.hatch.version] path = "src/chat_audit_mcp/__init__.py"`）。

**验证**：`pip wheel --no-deps` 构建出 `chat_audit_mcp-0.1.7-py3-none-any.whl`，证明
动态版本读取正确。**以后定版本只需改 `__init__.py` 一处。**

## 能证明什么 / 不能证明什么

- 能证明：`allow_network=true` 的同意不会跨调用泄漏（181 条断言全绿，含上述 5 条
  负向回归）；版本号从包元数据到报告页脚一致。
- 不能证明：多线程并发下的 grant 状态恢复（当前 MCP stdio 部署是单线程，未做线程安全
  声明）；`consent_verifiable_by_gate` 依旧是 `false`（I9 未变，本次修复与真人验证无关）。

## 版本决策（留给所有者）

本次改动落在 0.1.7 之后但未 bump 版本。**下一个版本号（0.1.8 或其他）由项目所有者
决定后**，在 `src/chat_audit_mcp/__init__.py` 一处修改即可，pyproject 与所有模块自动
跟随。
