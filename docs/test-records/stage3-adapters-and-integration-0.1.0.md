# Stage 3.4–3.5 — reference adapters, determinism, integration checks

**Date:** 2026-12-11 · **Version:** evidence-mcp 0.1.0 (unreleased), chat-audit-mcp 0.4.1 baseline
**Environment:** Python 3.15 (pytest 9.2), Windows

## What changed

Stage 3.3 froze the public conformance suite; this record verifies the three
reference adapters that implement it and the stage 3.5 integration checks.

1. **Three reference adapters** in `chat_audit_mcp.evidence_adapters`
   (source-specific, main package only; import only the public `evidence_mcp`
   API, never the private core):
   - `ChatExportAdapter` — thin mapping of existing scan/query facts onto
     `EvidenceBundle`; no parsing logic reimplemented. `matched_count=None`
     is allowed and yields unknown result gates, never a fabricated zero.
   - `EventJsonlAdapter` — synthetic newline-delimited structured events;
     real EOF, malformed-line counting, best-effort scope classification.
   - `EmailCsvAdapter` — synthetic headerless-ish CSV with a `date` column;
     missing/unparseable date becomes a scope-unknown parse error.
   All three pass the same public suite via `check_adapter_contract()` and
   `run_standard_suite()`.
2. **Source-specific boundary tests** — EOF false, in-scope parse error,
   confirmed cap omission, boundary-does-not-cover-scope, missing date column.
   A test fixture whose observed bounds did not span the request correctly
   failed (adapter refused to claim coverage) — this is the intended behavior
   and was fixed by widening the fixture, not by weakening the adapter.
3. **Determinism / replay tests** (`packages/evidence-mcp/tests/test_determinism.py`)
   naming the review properties: canonical digests ignore evidence and field
   order; same input rebuilds the same receipt; version change alters the
   execution fingerprint but not the input digest; verify and replay are
   separate; a receipt proves judgment/record consistency only.
4. **Dependency-direction check** — no `chat_audit` import anywhere in
   `evidence_mcp` source; main `pyproject.toml` declares `evidence-mcp>=0.1.0`.
5. **Wheel build + clean-target install smoke** — `evidence_mcp-0.1.0-py3-none-any.whl`
   contains 11 modules (incl. `contract.py`, `conformance.py`) and no
   chat-audit-mcp module. Installed into an isolated target, a third-party
   adapter ran `run_standard_suite()` → **PASS 32/32**, `sys.modules` had no
   `chat_audit_mcp` entry.

## Results

| Suite | Result |
| --- | --- |
| `packages/evidence-mcp/tests/` | **163 passed + 55 subtests** (was 156 → +7 determinism) |
| `tests/` (main) | **372 passed + 71 subtests** (was 358 → +14 adapters) |
| `tests/test_evidence_adapters.py` | 14 passed |
| Wheel build + isolated install + public conformance | PASS 32/32, zero chat-audit leakage |

Subpackage grew 156 → 163 (7 determinism tests); main package grew 358 → 372
(14 adapter tests). The determinism adapter-rebuild case lives in the main
package because it imports the main-package adapters.

## What this proves / does not prove

- **Proves:** three independent source implementations satisfy one frozen
  public standard; the core is source-neutral and dependency-direction is one-way;
  the published wheel exposes the full portable API in isolation; judgment
  output is deterministic and replayable under pinned versions.
- **Does not prove:** that source data itself is truthful (a receipt attests to
  judgment/record consistency, not to the truth of the underlying export);
  that a real third party outside this repository has adopted the suite;
  cross-domain value on RAG / agent tool output (that is stage 4).
- **Known boundary:** `frozen=True` does not deep-freeze nested `dict` values;
  `ERC._json_value` freezes lists to tuples but leaves mappings as plain dict
  ("deep immutability is a P1 decision" in code). The portable bundle uses
  tuples throughout, so this gap does not affect `EvidenceBundle`.
