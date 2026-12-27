# Blind adapter implementation report

Author: independent Python developer (LLM run 1)
Adapter: `blind_adapter.py` → class `BlindChatExportAdapter`
Data source: `messages.jsonl` (20 lines, one corrupt line)

## 1. Gate mapping, in my own words

The adapter does a single full-file scan of the JSONL, classifying every
non-blank line as either a well-formed `{"ts", "sender", "text"}` record or a
record error. The five gate facts fall out of that scan as follows.
**source_exhausted=True** because a local file read ends at EOF — the source
has a defined end and we reached it. **record_errors=1** because line 6 is
not valid JSON; since its timestamp is unrecoverable I cannot prove it lies
outside the requested window, so I count it as a *relevant* error rather
than ignoring it. **scope_coverage_proven=None** for the same reason: the
corrupt line sits between in-window records (03-08 and 03-09), and whether
it was an in-scope record I failed to see is unknowable, so the coverage
claim stays unknown — the code path that would set `True` is only reachable
when every line parsed and at least one in-scope record anchors the window.
**results_exhausted=True** because the scan examined every line; there is no
pagination left to walk. **cap_has_more=False** because no result cap was
applied at all, so omission-by-cap is affirmatively ruled out, not merely
unknown. Descriptive detail: `observed_first=2026-03-06T10:00:00Z`,
`observed_last=2026-03-19T23:59:59Z` (half-open `[start, end)` excludes the
03-20T00:00:00 record), `declared_start/declared_end=None` (a raw JSONL
declares no coverage bounds). `basis_refs` names the file, the full-scan
line range, and the corrupt line so the claim is checkable, even though the
coverage verdict itself is unknown.

## 2. Acceptance check output

Command (Git Bash):

```bash
cd "C:/Users/35742/WorkBuddy/2026-11-30-15-45-44/blind-llm-run1"
export PYTHONPATH="C:/Users/35742/Documents/Codex/2026-11-28/new-chat/outputs/chat-audit-mcp/packages/evidence-mcp/src"
"C:/Users/35742/AppData/Local/Programs/Python/Python315/python.exe" -c "
from blind_adapter import BlindChatExportAdapter
from evidence_mcp.conformance import run_standard_suite
r = run_standard_suite(BlindChatExportAdapter())
print(r.summary())
[print(f.case_id, f.detail) for f in r.failures]
"
```

Exact output:

```
PASS 32/32 checks (suite 0.1.0)
```

No failures were printed (exit code 0).

## 3. Ambiguity notes — where the docs were unclear and what I decided

These are the points where I had to guess; each names the document and
section that failed to decide it for me.

1. **"Relevant" record errors is undefined.**
   `contract.md` (Gate facts and polarity) says `record_errors` counts
   "record errors" and the schema (`evidence-bundle.schema.json`,
   `record_errors`) says "Count of relevant record errors" — but neither
   defines *relevant to what*. Is a corrupt line before the requested
   window relevant? After it? Inside it? Inside it only if its timestamp
   would fall there (which is unknowable for an unparseable line)?
   **Decision:** any line whose timestamp cannot be recovered is counted,
   because I cannot prove it is out of scope; positional adjacency to
   in-scope records makes ignoring it look like "safe-looking" rounding.
   A doc statement like "an error is relevant if the adapter cannot prove
   the record is outside the requested scope" would have removed the guess.

2. **What `scope_coverage_proven` actually requires for a filter-style
   source.** `contract.md` (Coverage proof rule) says equal
   declared/observed bounds are not proof and demands non-empty
   `basis_refs`, but never states what *does* constitute proof for a
   source where the time window is a filter applied over a fully-read
   file. If every line parses and the file is read to EOF, is the scope
   then proven (all matching records were necessarily seen)? Or is
   something stronger required? The worked example in `contract.md`
   (Minimal third-party adapter) hard-codes `True` with a
   `"snapshot-1:line-0:line-999"` ref, which looks exactly like "I read the
   whole file", suggesting a full scan plus refs is enough. **Decision:** a
   full EOF scan with zero unparseable lines and at least one in-scope
   record proves coverage; one unrecoverable line anywhere in the file
   makes it unknown (`None`). My chosen stance — that a corrupt line
   anywhere in the file (not just inside the window) breaks the proof — is
   probably stricter than intended; nothing in the docs pins it down.

3. **`None` vs `False` for a gate that is *determined to be unproven*.**
   `contract.md` (Gate facts and polarity) gives the pass condition
   (`True`) and says `None` means unknown, but never says when `False` is
   the correct honest value for `scope_coverage_proven`. Is `False`
   reserved for "I positively determined the scope is not covered"?
   `conformance.md` G04 says "requested scope not proven" →
   `SCOPE_COVERAGE_UNPROVEN`, which conflates `False` and `None` at the
   verdict level while the bundle keeps three states. **Decision:** I use
   `None` when I cannot determine it, and reserve `False` for a positive
   determination that the window is not covered. My code never actually
   emits `False` for this field; a doc example of a legitimate `False`
   would have helped.

4. **`cap_has_more=False` for an adapter that applies no cap at all.**
   The schema (`cap_has_more`) says `False` means "proven no omission" and
   the contract's polarity table shows the pass condition as `False`, but
   neither distinguishes "no cap was applied" from "a cap was applied and
   confirmed to have omitted nothing". Are both honestly `False`? Or should
   a cap-less adapter return `None` because no cap was ever in play?
   **Decision:** `False` — no cap existed, therefore no cap omitted
   anything; this is a proof of no omission, not an unknown.

5. **Are `declared_start`/`declared_end` usable when the source declares
   nothing?** The schema marks them optional-and-nullable ("Source-declared
   coverage bound"), but the contract's example passes the *request's*
   start/end into them (`declared_start=request.start`), which is a
   different thing entirely — that copies what was asked, not what the
   source declares. For a raw JSONL there is no declaration. **Decision:**
   `None` for both; I also record the whole-file first/last record times
   nowhere in the bundle (they are adapter-owned detail per `contract.md`
   "Adapter-owned evidence"), and `observed_first/last` carry the in-scope
   window observations only. The example's use of the request bounds for
   these fields looks actively misleading and I did not follow it.

6. **Whether `basis_refs` may be non-empty when `scope_coverage_proven` is
   not `True`.** The constructor rejects `True` with empty refs
   (`contract.md`, Coverage proof rule), but nothing says whether refs are
   meaningful or permitted when the claim is `None`/`False`. **Decision:** I
   always emit refs describing what was scanned (file, full line range,
   corrupt line) so a human can check my reasoning even when the verdict is
   unknown. The suite accepted this, but the semantics are undocumented.

7. **Suite pass criteria vs adapter semantics.** `conformance.md` §4
   describes PASS/FAIL for *verdicts*, and §5 describes the adapter checks
   A01–A05; TASK.md §4 says "you pass when the summary reports all checks
   passing (32/32)". It was not obvious from the docs whether the adapter
   track requires my bundle to yield a `COMPLETE` verdict, or merely to be
   structurally and behaviorally well-formed (my bundle yields
   RECORD_ERRORS / partial because of the corrupt line, by honest design).
   **Decision:** implemented honestly (partial verdict) and trusted that
   32/32 is the real criterion — it passed, so the adapter track indeed
   only checks contract behavior, not gate outcomes. The docs could state
   this explicitly.

8. **Blank-line policy.** Neither `contract.md` nor the schema defines
   whether a blank line in a JSONL export counts as a record error.
   **Decision:** skipped without counting as an error (no record content);
   arguably it could be `record_errors` material for a strict parser.

9. **Timezone handling.** TASK.md says timestamps are RFC 3339 UTC; the
   schema pattern permits optional fractional seconds but no timezone
   offsets other than `Z`. Nothing says what to do with a naive or
   non-UTC-offset timestamp if one appeared. **Decision:** naive → assume
   UTC; anything with a recoverable offset → convert to UTC; anything else
   → that line is a record error. Not exercised by this data file.

## 4. Why "zero results" does not justify an ABSENT claim

An ABSENT claim asserts that *no* matching record exists anywhere in the
requested scope. Zero *observed* results is compatible with two mutually
exclusive worlds: the scope truly contains no match, or the search never
actually covered the scope — the source was truncated, a page was skipped,
a cap silently dropped rows, a line failed to parse (exactly the situation
in this file, where one corrupt line makes it unknowable whether I saw
every in-scope record). Zero results distinguish nothing between these
worlds; only the five gate facts do. Until `source_exhausted`,
`record_errors`, `scope_coverage_proven`, `results_exhausted` and
`cap_has_more` all say the search really swept the whole scope, "absent"
is an inference from silence. The contract's rule that unknown stays
`None` — never rounded to a passing-looking `False`/`0` — exists precisely
so that silence cannot be laundered into a positive negative claim. In ERC
terms this is the EXISTS/ABSENT asymmetry: one verified witness proves
EXISTS, but a partial source never proves ABSENT — it renders the verdict
indeterminate.
