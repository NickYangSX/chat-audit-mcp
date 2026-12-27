# Blind implementer task — LLM run

You are an independent Python developer implementing an evidence adapter
against a public protocol. **You have never seen the repository this task
came from, and you must not look at it.** Everything you need is a public
document listed below.

Succeed, and the contract is shown to stand on its own; struggle, and the
struggle itself is valuable evidence about where the public docs are
ambiguous.

---

## 1. The one-sentence contract

An adapter answers exactly one question — *what evidence was actually
obtained?* — by returning an `EvidenceBundle` with five gate facts. It never
decides whether a claim is true.

**The non-negotiable rule:** `None` means *unknown*. Never substitute
`False`, `0`, or any "safe-looking" default to make a report look complete.
Unknown is not failure and not success — it is a third state that the
contract preserves end to end.

---

## 2. Read these public documents (and only these)

| Document | What it defines |
| --- | --- |
| Portable evidence contract | The five objects, gate polarity, coverage proof rule, serialization |
| Conformance standard | The 11-scenario matrix, three tracks, PASS/FAIL rules |
| Wire schema | The JSON shape your bundle must serialize to |
| Package README | Install + minimal public API use |

Absolute paths on this machine (read exactly these four, nothing else from
the repository):

1. `C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp\packages\evidence-mcp\docs\contract.md`
2. `C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp\packages\evidence-mcp\docs\conformance.md`
3. `C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp\packages\evidence-mcp\docs\evidence-bundle.schema.json`
4. `C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp\packages\evidence-mcp\README.md`

**Hard rules:**

- Do NOT read any other file in that repository — in particular no adapter
  implementations, no test files, no Python source of `evidence_mcp` or
  `chat_audit_mcp`, no other docs.
- Do NOT browse the repository's directories.
- You MAY import and run the installed public package (see §4) — using the
  public API is the point; reading its source is not.
- If any document is unclear, **that is a finding** — record it in your
  report. Do not resolve ambiguity by reading the repository's source.

---

## 3. What you must implement

Your assigned data source is a JSONL chat export:

`C:\Users\35742\WorkBuddy\2026-11-30-15-45-44\blind-llm-run1\messages.jsonl`

(20 lines; each valid line is `{"ts": <RFC 3339 UTC>, "sender": <str>,
"text": <str>}`. The file is a plain local file — read it however you like.)

Your adapter must answer this request:

```python
EvidenceRequest(start=datetime(2026, 3, 5, tzinfo=timezone.utc),
                end=datetime(2026, 3, 20, tzinfo=timezone.utc))
```

An adapter class with exactly one method:

```python
def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle: ...
```

Constraints:

1. Import **only** the public `evidence_mcp` API (e.g. `EvidenceRequest`,
   `EvidenceBundle`). Do **not** import `chat_audit_mcp`.
2. Do not modify the `evidence_mcp` package, its tests, or the schema.
3. Map the file's facts onto the five gates honestly. Where the file cannot
   tell you something, return `None`.
4. If you claim `scope_coverage_proven=True`, supply non-empty `basis_refs`
   naming checkable evidence. The constructor enforces this.

Write exactly two files into
`C:\Users\35742\WorkBuddy\2026-11-30-15-45-44\blind-llm-run1\`:

- `blind_adapter.py` — your adapter (self-contained, stdlib + `evidence_mcp`
  only; at module level expose a class `BlindChatExportAdapter` whose
  constructor takes the path to the JSONL file, defaulting to
  `messages.jsonl` in the same directory as the module).
- `REPORT.md` — your report (see §5).

---

## 4. Acceptance check (run it, do not guess)

```bash
cd C:\Users\35742\WorkBuddy\2026-11-30-15-45-44\blind-llm-run1
set PYTHONPATH=C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp\packages\evidence-mcp\src
"C:\Users\35742\AppData\Local\Programs\Python\Python315\python.exe" -c "from blind_adapter import BlindChatExportAdapter; from evidence_mcp.conformance import run_standard_suite; r = run_standard_suite(BlindChatExportAdapter()); print(r.summary()); [print(f.case_id, f.detail) for f in r.failures]"
```

(If you prefer, write a tiny runner script instead of `-c`; that is fine.
Note: the shell is Git Bash, so use `export PYTHONPATH=...` syntax if you
write bash commands.)

You pass when the summary reports all checks passing (suite 0.1.0: 32/32
including the adapter track).

---

## 5. What to report (REPORT.md)

1. A one-paragraph description of how you mapped the file onto the five
   gates, in your own words.
2. The exact `report.summary()` output you obtained, and the command you
   used.
3. **Every point where the public docs were unclear or you had to guess** —
   even if you passed. For each: which document and section, what was
   ambiguous, and what you decided. These notes are the most useful output
   of this task.
4. State, in your own words, why "zero results" does not automatically
   justify an ABSENT claim when coverage is unproven.

Do not submit "it passes" alone. A passing adapter with no ambiguity notes
is less informative than a partial attempt that found a real spec hole.
