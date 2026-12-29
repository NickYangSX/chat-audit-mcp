# Gate B — Independent Adapter Implementer Task / 独立适配器实现任务

> English below, 中文对照在每段之后。

You are invited to independently implement an adapter for the EBC  
(Evidence-Bounded Claims) portable contract. The goal is to prove the contract  
stands on its own: someone who has never seen the originating project should be  
able to implement it from public documents alone.

邀请你独立为 EBC（Evidence-Bounded Claims，证据边界声明）可移植契约实现一个适配器。目标是证明这套契约能独立站住脚：一个从没见过原始项目的人，仅凭公开文档就能实现它。

This task provides **specifications, not solutions**. No adapter source code,  
no conformance answer key, and no links to any existing implementation are  
included. Everything you need is in the four public documents collected in the  
`EBC_PUBLIC_DOCS.md` file in this same Gist.

本任务只提供**规范，不提供答案**。不含任何适配器源码、一致性测试答案，也没有指向任何现有实现的链接。你所需的一切都在本 Gist 的 `EBC_PUBLIC_DOCS.md` 文件里，共 4 份公开文档。

---

## 1. The one-sentence contract / 一句话契约

An adapter answers exactly one question — *what evidence was actually  
obtained?* — by returning an `EvidenceBundle` with five gate facts. It does not  
decide whether a claim is true; that is the separate ERC judgment layer's job.

适配器只回答一个问题——*实际拿到了什么证据？*——方式是返回一个含五个门事实的 `EvidenceBundle`。它不判断某个声明真假，那是独立的 ERC 判定层的工作。

**The non-negotiable rule:** `None` means *unknown*. Never substitute `False`,  
`0`, or any "safe-looking" default to make a report look complete. Unknown is a  
third state the contract preserves end to end.

**不可妥协的规则：** `None` 表示*未知*。绝不要用 `False`、`0` 或任何"看起来安全"的默认值把报告伪装成完整。未知是契约端到端保留的第三种状态。

---

## 2. Read the four public documents (in this Gist) / 阅读四份公开文档（在本 Gist 内）

All four documents are collected, in this order, in the **`EBC_PUBLIC_DOCS.md`**  
file in this same Gist:

四份文档按以下顺序收录在本 Gist 的 **`EBC_PUBLIC_DOCS.md`** 文件里：

1. **Portable evidence contract** — five objects, gate polarity, coverage proof rule / 可移植证据契约——五个对象、门的方向、覆盖证明规则
2. **Conformance Standard** — 11-scenario matrix, three tracks, PASS/FAIL rules / 一致性标准——11 场景矩阵、三条轨道、通过/失败规则
3. **Wire schema** — the JSON shape your bundle must serialize to / 线格式 schema——你的 bundle 必须序列化成的 JSON 形状
4. **Package README** — install + minimal public API use / 包 README——安装 + 最小公开 API 用法

**Isolation rule:** read only this Gist. Do not visit any external repository,  
do not browse its source tree, and do not search for an existing adapter — doing  
so invalidates the test. If a document is unclear, that is a finding: record it  
in your report rather than resolving it by reading source code.

**隔离规则：** 只读本 Gist。不要访问任何外部仓库、不要浏览其源码树、不要搜索现有适配器——否则测试失效。如果文档有不清楚的地方，那本身就是一条发现：请记录到报告里，而不是去读源码解决。

---

## 3. What you must implement / 你要实现什么

Install / 安装: `pip install evidence-mcp==0.1.0`

One class, one method / 一个类，一个方法:

```python
def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle: ...
```

Constraints / 约束:

1. Import **only** the public `evidence_mcp` API (`EvidenceRequest`,  
   `EvidenceBundle`, `EvidenceAdapter`, `run_standard_suite`). Do not import any  
   other package from the same project. / 只 import 公开的 `evidence_mcp` API（`EvidenceRequest`、`EvidenceBundle`、`EvidenceAdapter`、`run_standard_suite`）。不要 import 同一项目的任何其他包。
2. Do **not** modify `evidence_mcp` source, its tests, or the frozen schema. / 不要修改 `evidence_mcp` 源码、测试或冻结的 schema。
3. Pick any data source you like — a CSV export, a log file, an API response, a  
   toy in-memory list. The source is yours; the contract is not. / 数据源随便选——CSV 导出、日志文件、API 响应、玩具级内存列表都行。数据源是你的，契约不是。
4. Map your source's facts onto the five gates honestly. Where the source  
   cannot tell you something, return `None`. / 如实把你数据源的事实映射到五个门。数据源无法告诉你的地方，返回 `None`。
5. If you claim `scope_coverage_proven=True`, supply non-empty `basis_refs`  
   naming checkable evidence (snapshot ids, offsets, record ids). / 若你声明 `scope_coverage_proven=True`，必须提供非空的 `basis_refs`，指名可核对的证据（快照 id、偏移量、记录 id）。

---

## 4. Acceptance checklist / 验收清单

Run the public suite against your adapter / 对你的适配器运行公开套件:

```python
from evidence_mcp.conformance import run_standard_suite

report = run_standard_suite(my_adapter, my_request)
assert report.ok, report.summary()
```

You pass Gate B when **all** of the following hold / 满足以下**全部**条件才算通过 Gate B:

- [ ] `report.ok` is `True` and `summary()` reports all checks passing  
  (suite 0.1.0: **32/32**, including the adapter track). / `report.ok` 为 `True` 且 `summary()` 报告所有检查通过（suite 0.1.0：含适配器轨道共 **32/32**）。
- [ ] A `None` gate fact survives `to_dict()` / `from_dict()` as JSON `null` —  
  never silently becoming `false` or `0` (checks A03, A04). / `None` 门事实经 `to_dict()` / `from_dict()` 后仍是 JSON `null`——绝不悄悄变成 `false` 或 `0`（检查 A03、A04）。
- [ ] Your `scope_coverage_proven=True` claim, if any, carries checkable  
  `basis_refs` (check C01). / 你的 `scope_coverage_proven=True` 声明（若有）带有可核对的 `basis_refs`（检查 C01）。
- [ ] You did not modify `evidence_mcp` source or import the originating project. / 你没有修改 `evidence_mcp` 源码，也没有 import 原始项目。
- [ ] You can state, in your own words, why "zero results" does **not**  
  automatically justify an ABSENT claim when coverage is unproven. / 你能用自己的话说明：为什么覆盖未被证明时，"零结果"**不能**自动支撑 ABSENT（不存在）声明。

The suite has no "pass with warnings" state / 该套件没有"带警告通过"这一档。

---

## 5. What to report back / 要回报什么

Submit a short report with / 提交一份简短报告，含:

1. Your adapter source (or a link). / 你的适配器源码（或链接）。
2. The exact `report.summary()` output. / `report.summary()` 的准确输出。
3. The command and environment used to run it. / 运行所用命令与环境。
4. **Every point where the public docs were unclear or you had to guess**, even  
   if you passed. These notes are the most valuable output of Gate B — they  
   tell us whether the spec is genuinely portable. / **每一处公开文档不清楚、或你不得不猜测的地方**，即使通过了也要写。这些记录是 Gate B 最有价值的产出——它们告诉我们规范是否真的可移植。

Submitting only "it passes" is not enough. A partial attempt that found a real  
spec hole is more informative than a clean pass with no notes. / 只回一句"通过了"不够。一个发现真实规范漏洞的部分尝试，比一份没有任何记录的干净通过更有价值。
