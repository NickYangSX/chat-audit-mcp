# Gate B — Independent Adapter Implementer Task

**Goal:** prove the EBC portable contract is implementable by someone who has
never seen this repository. You are that implementer. Succeed, and the contract
is shown to stand on its own; struggle, and the struggle itself is valuable
evidence about where the public docs are ambiguous.

This task deliberately gives you **specifications, not solutions**. There is no
adapter source, no conformance answer key, and no reference to internal modules
here. Everything you need is a public document.

---

## 1. The one-sentence contract

An adapter answers exactly one question — *what evidence was actually
obtained?* — by returning an `EvidenceBundle` with five gate facts. It never
decides whether a claim is true; that is the separate ERC layer's job.

**The non-negotiable rule:** `None` means *unknown*. Never substitute `False`,
`0`, or any "safe-looking" default to make a report look complete. Unknown is
not failure and not success — it is a third state that the contract preserves
end to end.

---

## 2. Read these public documents (and only these)

| Document | What it defines | Where |
| --- | --- | --- |
| Portable evidence contract | The five objects, gate polarity, coverage proof rule, serialization | `packages/evidence-mcp/docs/contract.md` |
| Conformance Standard | The 11-scenario matrix, five tracks (two conceptual categories: structural validity vs. semantic proof), PASS/FAIL rules | `packages/evidence-mcp/docs/conformance.md` |
| Wire schema | The JSON shape your bundle must serialize to | `packages/evidence-mcp/docs/evidence-bundle.schema.json` |
| Package README | Install + minimal public API use | `packages/evidence-mcp/README.md` |

Public GitHub URLs (for a truly external implementer, use these instead of a
local checkout):

- `https://github.com/NickYangSX/chat-audit-mcp/blob/main/packages/evidence-mcp/docs/contract.md`
- `https://github.com/NickYangSX/chat-audit-mcp/blob/main/packages/evidence-mcp/docs/conformance.md`
- `https://github.com/NickYangSX/chat-audit-mcp/blob/main/packages/evidence-mcp/docs/evidence-bundle.schema.json`
- `https://github.com/NickYangSX/chat-audit-mcp/blob/main/packages/evidence-mcp/README.md`

If any of these documents is unclear, **that is a finding** — record it in your
report. Do not resolve ambiguity by reading this repository's source.

---

## 3. What you must implement

An adapter class with exactly one method:

```python
def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle: ...
```

Constraints:

1. Import **only** the public `evidence_mcp` API (e.g. `EvidenceRequest`,
   `EvidenceBundle`, `EvidenceAdapter`, `run_standard_suite`). Do **not** import
   `chat_audit_mcp`.
2. Do **not** modify `evidence_mcp` source, its tests, or the frozen schema.
3. Pick any data source you like — a CSV export, a log file, an API response,
   a toy in-memory list. The source is yours; the contract is not.
4. Map your source's facts onto the five gates honestly. Where your source
   cannot tell you something, return `None`.
5. If you claim `scope_coverage_proven=True`, supply non-empty `basis_refs`
   naming checkable evidence (snapshot ids, offsets, record ids). The
   constructor enforces this.

---

## 4. Acceptance checklist (what passing means)

Run the public suite against your adapter:

```python
from evidence_mcp.conformance import run_standard_suite

report = run_standard_suite(my_adapter, my_request)
assert report.ok, report.summary()
```

You pass Gate B when **all** of the following hold:

- [ ] `report.ok` is `True` and `report.summary()` reports all checks passing
      (as of suite 0.1.0: **32/32**, including the adapter track).
- [ ] Your adapter is accepted by the runtime-checkable `EvidenceAdapter`
      protocol (`A01`).
- [ ] A `None` gate fact you return survives `to_dict()`/`from_dict()` as JSON
      `null` — never silently becoming `false` or `0` (`A03`, `A04`).
- [ ] You did not touch `evidence_mcp` source or import `chat_audit_mcp`.
- [ ] Your `scope_coverage_proven=True` claim (if any) carries checkable
      `basis_refs` (`C01`).
- [ ] You can state, in your own words, why "zero results" does **not**
      automatically justify an ABSENT claim when coverage is unproven.

The suite has **no "pass with warnings"** state. A green verdict is not a
coverage proof; the suite tests both tracks separately on purpose.

---

## 5. What to report back

Submit a short report with:

1. Your adapter source (or a link).
2. The exact `report.summary()` output.
3. The command / environment you used to run it.
4. **Every point where the public docs were unclear or you had to guess**, even
   if you passed. These notes are the most useful output of Gate B — they tell
   us whether the spec is genuinely portable.

Do not submit "it passes" alone. A passing adapter with no ambiguity notes is
less informative than a partial attempt that found a real spec hole.

---

## 6. Status of this task package

This package is a **standing invitation**: the threshold has been crossed,
and the channel stays open.

- **Run 1 complete (2026-12-29)** — an external implementer who reports
  never having seen this repository passed 32/32 + 5/5 (suite 0.1.0) and
  returned nine documented doc ambiguities (RT-2-1…RT-2-9 in
  `validation/blind-llm/AMBIGUITY_LOG.md`). Ledger:
  [`RUNS.md`](RUNS.md); submission archived verbatim in [`run1/`](run1/).
- Additional independent runs are welcome with **no deadline** (winter-break
  submissions included). Each is recorded as the next run in
  [`RUNS.md`](RUNS.md); additional independent ambiguity notes are more
  portability evidence, not homework to catch up on.
- The four public documents in §2 were clarified prose-only in `6b562f1`
  after the run-1 blind-LLM exercise (7 actionable ambiguities recorded in
  `validation/blind-llm/AMBIGUITY_LOG.md`); no wire schema or package version
  changed. The implementer needs **only** those four documents — do not point
  them at the rest of this repository.
- Reference adapters that pass the suite live inside this repository
  (`chat_audit_mcp.evidence_adapters`: chat / synthetic JSONL / synthetic
  email; plus `validation/rag-fts5/`). They are **not** part of the handout
  and must not be consulted by the implementer.
- A Pydantic consumer simulation exists in `validation/gate-b/` — it proves a
  third-party **toolchain** can consume the wire contract, but it is **not** a
  substitute for an external human implementer.

Gate B's completion condition — an actual external implementer finishes
sections 3–5 — has been met by Run 1. Gate C (external PR / independent
review / third-party integration) is a separate, later signal.
