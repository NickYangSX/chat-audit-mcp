# EBC portable contract — clarifications

> Supplementary notes for independent implementers. These answer questions  
> raised by three independent AI implementations that built an adapter from  
> `EBC_PUBLIC_DOCS.md` alone and passed the public suite (32/32).
>
> **Status:** non-normative aid. The four frozen documents in  
> `EBC_PUBLIC_DOCS.md` remain the authoritative contract. Where a clarification  
> and a frozen document appear to differ, the frozen document wins — but the  
> intent here is to spell out what the documents already imply, not to change  
> any rule. Nothing in this file adds a new gate, weakens the three-state rule,  
> or alters the schema.
>
> 面向独立实现者的补充说明。以下回答来自三份独立 AI 实现（仅凭公开文档  
> 实现适配器并通过公开套件 32/32）实际提出的疑问。
>
> **地位：非规范辅助。** `EBC_PUBLIC_DOCS.md` 里的四份冻结文档仍是权威契约。  
> 若本文件与冻结文档看似冲突，以冻结文档为准——本文件旨在把文档已隐含的  
> 意思写明，不改变任何规则，不新增门、不削弱三态规则、不改动 schema。

---

## 1. Python constructor types vs. wire JSON types

**Question:** the schema shows `basis_refs` as a JSON array and timestamps as  
RFC 3339 strings, but the Python constructors want `tuple[str, ...]` and  
`datetime`. Which is authoritative?

**Answer:** both are correct at their own layer.

- **In memory (Python)**, use `datetime` for all time fields  
  (`start`, `end`, `declared_start`, `declared_end`, `observed_first`,  
  `observed_last`) and a `tuple[str, ...]` for `basis_refs` and  
  `query_filters`. The dataclasses are frozen and validate at construction.
- **On the wire (JSON)**, use `to_dict()` / `from_dict()`. `to_dict()` emits  
  UTC RFC 3339 strings ending in `Z` and lists for the tuple fields;  
  `from_dict()` parses them back. Do not hand the dataclass to `json.dumps` —  
  Python's default encoder is not the protocol, and it cannot serialize  
  `datetime`.

Rule of thumb: construct with Python types, serialize with `to_dict()`.

问：schema 里 `basis_refs` 是 JSON 数组、时间戳是 RFC3339 字符串，但 Python  
构造器要 `tuple` 和 `datetime`，以哪个为准？

答：两层都对。内存里用 `datetime` 和 `tuple`；上线格式用 `to_dict()` /  
`from_dict()` 转换（时间变 `Z` 结尾字符串，tuple 变 list）。不要用  
`json.dumps` 直接序列化 dataclass——Python 默认编码器不是本协议格式。

---

## 2. `cap_has_more` / `result_limit_reached` and the two layers

**Question:** `EvidenceBundle` has a gate named `cap_has_more`, but the README's  
low-level `assess_completeness(...)` uses `result_limit_reached`. How do they map?

**Answer:** they are the same fifth gate seen from two layers.

- `EvidenceBundle.cap_has_more` is the **bundle-level field name**.
- `result_limit_reached` is the **argument name** in the low-level  
  `assess_completeness()` function and its reason-code basis  
  (`result_limit_reached` / `result_limit_unknown`).

You only need the bundle field for this task — `bundle.assess()` calls the  
low-level function for you and passes `cap_has_more` as `result_limit_reached`.  
`BasisLabels` is likewise a low-level customization hook; you do not need it  
unless you want to supply your own reason strings.

问：`EvidenceBundle` 的门叫 `cap_has_more`，README 低层函数用  
`result_limit_reached`，怎么映射？

答：是同一个第五门的两层名字。任务里只需填 `bundle.cap_has_more`，  
`bundle.assess()` 会自动把它当 `result_limit_reached` 传给低层函数。  
`BasisLabels` 是低层的可选定制钩子，一般不用。

---

## 3. `cap_has_more` has opposite polarity — and `False` is a positive claim

**Question:** for `source_exhausted`, `False` means "not exhausted" (a failure).  
For `cap_has_more`, `False` seems to pass. This asymmetry is easy to read backwards.

**Answer:** correct — read each gate by what its name asserts:

- `source_exhausted=True` → source scan reached its end → **pass**.
- `results_exhausted=True` → pagination done → **pass**.
- `cap_has_more=True` → a result limit **did** omit records → **fail**.
- `cap_has_more=False` → you can affirm no omission happened → **pass**.

The asymmetry is deliberate: the first two assert a *completed* state, the  
last asserts an *absence of omission*. So `cap_has_more=False` is not a lazy  
default — it is a positive claim that you verified no cap cut results. If you  
cannot tell, use `None` (which fails closed), **not** `False`. A common mistake  
is writing `cap_has_more = (max_messages is None)` — that asserts "no omission"  
even when you never checked. Only return `False` when the request had no cap  
*or* you confirmed the cap did not truncate anything.

问：`cap_has_more` 的极性跟其他门相反，`False` 算通过，容易读反。

答：按门名断言的方向读。前两个门断言"已完成"，`True` 通过；`cap_has_more`  
断言"是否有遗漏"，`True` 是有遗漏（失败），`False` 是你能确认无遗漏（通过）。  
所以 `False` 不是懒默认值，是一个正面声明——不确定就返回 `None`（会 fail closed），  
不要写 `False`。`cap_has_more=(max_messages is None)` 是典型错误。

---

## 4. `scope_coverage_proven`: `None` vs `False`

**Question:** the iron rule says "unknown → `None`", but when the source proves  
coverage is *not* established, should that be `False` or `None`?

**Answer:** use this decision rule:

- `True` — you have affirmative proof the requested range is fully covered,  
  **and** you supply non-empty `basis_refs` naming checkable evidence.
- `False` — the source lets you determine coverage does **not** hold (e.g. its  
  declared window does not contain the request, or you found a gap). This is a  
  known negative.
- `None` — you genuinely cannot tell (e.g. the source declares no coverage  
  window at all). Unknown stays unknown.

Note that `scope_coverage_proven=True` with empty `basis_refs` is rejected at  
construction. Declared/observed bounds alone never prove coverage of the  
interior — a window with no internal gaps needs a checkable continuity proof.

问："不知道返回 None"，但"能证明不成立"该用 False 还是 None？

答：能确定不成立→`False`；真不知道→`None`；有可核对证据证明完整覆盖→`True`  
且必须带非空 `basis_refs`。`True` + 空 `basis_refs` 会在构造时被拒。  
只有首末边界相等不算覆盖了中间——需要可核对的连续性证明。

---

## 5. `query_filters`, `offset`, `page_size` — are they mandatory?

**Question:** the request carries `query_filters`, `page_size`, `offset`, but  
the docs say `query_filters` is adapter-owned and don't require honoring them.  
Must an adapter implement these?

**Answer:** no — not for conformance. These are **requested** parameters, not  
facts you must fabricate.

- `query_filters` is opaque, adapter-defined semantics. The public docs do not  
  define a filter format, so an adapter may decline to implement it. The  
  honest behaviour is: if a non-empty filter arrives that you cannot honor,  
  do not claim coverage — return `scope_coverage_proven=None` (or `False` if  
  you can determine coverage fails). This is what the third implementation did.
- `page_size` / `offset` describe how a page-based source was read. An adapter  
  over a source with no pagination may use them to reason about `cap_has_more`  
  and `results_exhausted`, but is not required to expose pagination it never  
  had. A one-shot full scan legitimately reports `results_exhausted=True`.

The non-negotiable rule still applies: never turn "I did not handle this" into  
a confident `False`/`0`. Use `None`.

问：请求带 `query_filters`/`offset`/`page_size`，适配器必须实现吗？

答：一致性测试不要求。它们是"请求参数"，不是你必须编造的事实。遇到无法实现  
的非空过滤器，诚实做法是不要声明覆盖——返回 `None`（或能判定不成立时 `False`）。  
无分页的数据源可以如实报 `results_exhausted=True`。铁律不变：没处理就别写成  
`False`/`0`，用 `None`。

---

## 6. `source_exhausted` and `record_errors` on a filtered query

**Question:** how should these be judged when the query filters the source?

**Answer:** these two describe the **scan**, not the result set.

- `source_exhausted=True` means the adapter read the source to its defined end,  
  regardless of how many records matched. A full scan of an in-memory list is  
  exhausted even if zero records matched.
- `record_errors` is the count of parse/read errors among the records examined  
  while answering. Clean data → `0`. If the source cannot tell you whether  
  errors occurred → `None`, never `0`.

问：过滤查询下怎么判定这两个门？

答：它们描述的是"扫描过程"，不是结果集。读到源定义末端就是  
`source_exhausted=True`，哪怕零命中。`record_errors` 是回答过程中遇到的  
解析/读取错误数；无法知道就返回 `None`，不要写 `0`。

---

## 7. `observed_first` / `observed_last` are descriptive, not proof

**Question:** these are called boundary details — what value should they take,  
and do they prove anything?

**Answer:** they are **descriptive bounds only**. They never prove coverage and  
never prove absence of internal gaps (see the `G08_BOUNDS_ALONE` check).

Report the first and last timestamps of the records you actually observed. For  
a paginated/capped request, the third implementation reported the bounds of all  
time-matched records, unaffected by `offset`/`page_size`/cap; another valid  
choice is the bounds of the current page, as long as you stay consistent and  
never promote them into a coverage claim. No matching records → both `None`.

问：`observed_first/last` 取什么值，能证明什么吗？

答：只是描述性边界，不证明覆盖、也不证明中间无缺口（见 `G08` 检查）。  
一般取实际观察到的记录首末时间；零命中则都为 `None`。不要把它们升级成覆盖证明。

---

## 8. Helper APIs the public docs don't spell out

**Question:** the docs never mention `default_request()` or the  
`ConformanceReport` API, but implementations needed them.

**Answer:** these are part of the public `evidence_mcp.conformance` module:

- `default_request()` — a ready `EvidenceRequest` over `2026-01-01` to  
  `2026-02-01`. Use it when you have no particular request of your own.
- `run_standard_suite(adapter, request)` — all tracks, adapter track included  
  when an adapter is passed. This is the single acceptance entry point.
- `check_adapter_contract(adapter, request)` — the **adapter track only**  
  (5 checks). Useful for a focused self-test.
- `ConformanceReport` — `report.ok` (property), `report.summary()` (method),  
  `report.failures` (**property**, not a method — `failures()` raises  
  `TypeError`). Each result has `case_id`, `track`, `passed`, `detail`.

问：文档没提 `default_request()` 和 `ConformanceReport` API。

答：都在公开模块 `evidence_mcp.conformance` 里。`default_request()` 是  
2026-01 到 02 的现成请求；`run_standard_suite` 跑全部轨道，  
`check_adapter_contract` 只跑 5 项适配器轨道。注意 `report.failures` 是属性不是方法。

---


## 9. What "32/32" does and does not prove (suite boundary)

**Question:** does passing 32/32 prove my adapter's five gates are semantically
correct — i.e. honestly mapped to my data source?

**Answer:** **no.** This is the single most important clarification. Read it
carefully; it changes how you should describe the result.

The 32 checks split into:

| Track | Count | What it exercises |
|---|---|---|
| gate | 8 | verdict mapping on **synthetic** bundles |
| terminal | 2 | terminal status bypass, synthetic |
| coverage | 5 | coverage semantics on **synthetic** bundles |
| metamorphic | 12 | monotonicity rules on **synthetic** bundles |
| **adapter** | **5** | the only checks that call **your** `collect_evidence()` |

The 27 non-adapter checks use library-built synthetic bundles; they verify the
**library's own logic**, not your adapter. The 5 adapter checks (A01–A05) are
**structural**: Protocol shape, return type, `to_dict`/`from_dict` round-trip,
`None`→`null` preservation, and that `assess()` returns a valid object. **None
of the 32 checks inspects whether your gate values are semantically honest**
(e.g. whether your `scope_coverage_proven=True` really is backed by your data).

Consequences:

- Passing 32/32 = "your adapter is structurally compliant and the library's
  own rules are correct." It does **not** mean "the contract verified your
  mapping is truthful." Semantic honesty is attested by **you**, in the report
  section where you explain each gate and list every guess.
- This is a known boundary of suite 0.1.0, not a bug. A future version may add
  a semantic track; the frozen contract and this suite are unchanged.
- Describe the result as: *"passes the structural conformance suite (32/32);
  gate-mapping honesty is self-reported in the accompanying notes."* Avoid
  claiming "32/32 proves the contract works end-to-end."

This is exactly why the task asks you to record every unclear point — those
notes, not the green checkmark, are the real evidence of portability.

问："32/32 通过"能证明我的五个门语义正确吗？

答：**不能。**这是最重要的一条。32 项里只有 5 项（adapter track）真正调用你的
适配器，且全是结构检查（协议形状、返回类型、序列化、null 保留、assess 合法）；
其余 27 项用库自带合成 bundle 自检。没有任何一项验证你的门值是否与数据源
诚实对应。所以"32/32"= 结构合规 + 库自身规则正确，不等于"契约验证了你的映射
真实"。门值的语义诚实由你在报告里自证——这正是任务要求记录每处猜测的原因。
对外请说"通过结构一致性套件（32/32）；门映射诚实性由随附说明自述"。

---

## Sources

Three independent implementations, all from `EBC_PUBLIC_DOCS.md` alone, all
reporting `PASS 32/32 checks (suite 0.1.0)`:

1. Codex — in-memory adapter, 7 clarifications. Verified by the project owner
   by re-running the adapter locally.
2. DeepSeek — toy log adapter with id-continuity coverage proof, 11
   clarifications. Re-run locally by the owner: 32/32 confirmed.
3. Codex — in-memory snapshot adapter, 6 clarifications. Re-run locally by the
   owner: 32/32 confirmed.

All three correctly restated the core rule: zero results alone do not justify
an ABSENT claim unless the requested range is proven fully covered.

来源：三份独立实现，均仅凭公开文档、均为 32/32，核心规则均正确复述。
项目所有者已本地复跑第二、三份确认输出真实。
