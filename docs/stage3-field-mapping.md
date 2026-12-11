# Stage 3.1 — Completeness field audit and contract mapping

Audited at commit `a636e68` (stage 2 closed). This document is the output of
stage 3.1: it maps every field the current chat adapter feeds into the
completeness decision onto the portable contract that stage 3.2 will freeze.
It audits existing code only; no interface is frozen here.

## 1. Three counts, not one

The "7 vs 9 fields" disagreement is a counting error, not a design flaw. The
same evidence has three legitimate granularities:

| Granularity | Count | What is counted |
| --- | --- | --- |
| Responsibility domains | 4 | scan, records, coverage, results |
| Portable gate inputs | 5 | `assess_completeness` parameters |
| Atomic source fields | 11 | fields read from `ScanReport`, env, and query state |

Future field changes must be traceable across all three columns.

## 2. Three findings that shape the contract

**Finding A — `has_more` is derived, not atomic.**
`server.py:1425` computes `has_more = page_end < matched_count`, with
`page_end = min(offset + page_size, max_messages, matched_count)` (`:1416`,
`:766`). The atomic inputs are `matched_count`, `offset`, `page_size`,
`max_messages` and the resulting `page_end`. A portable contract must carry
atomic fields (or explicitly named derivations), never a bare `has_more`
whose meaning the adapter alone knows.

**Finding B — the server cap state is two-valued; the library gate is
three-valued.**
`server.py:1426` computes `cap_reached = has_more and page_end >= max_messages`,
always a `bool`, passed to `result_limit_reached` at `:1550`. This is compliant:
the chat adapter has a full time index and can *prove* no cap omission, so its
`False` is evidence-backed. But a third-party adapter over a stream or an
API without a total match count cannot prove it; it must pass `None`. The
`bool | None` contract from stage 2 exists precisely for that case and must
survive into the portable wire format.

**Finding C — pagination and cap are already separate decisions.**
`cap_reached` requires `has_more`; `can_continue = has_more and not cap_reached`
(`:1427`). So "page has follow-up" and "cap caused permanent omission" are
distinct. The contract should name them separately
(`pagination_has_more`, `cap_has_more`) rather than expose one overloaded bool.

## 3. Field mapping

| Domain | Portable gate input | Current source field (location) | Derivation | Contract candidate (freeze in 3.2) |
| --- | --- | --- | --- | --- |
| scan | `source_exhausted` | `ScanReport.eof_reached` (`base.py:66`, read `server.py:1546`) | direct | `scan.eof_reached: bool` |
| records | `record_errors` | `in_scope_parse_errors`, `scope_unknown_parse_errors` (`server.py:575,577`, summed `:1540-1543`) | sum of two classes; `out_of_scope` excluded | `records.in_scope_errors: int`, `records.scope_unknown_errors: int` |
| records | — (evidence detail) | `out_of_scope_parse_errors` (`:576`) | excluded from gate, retained as basis | `records.out_of_scope_errors: int` |
| records | — (evidence detail) | `parse_error_details_truncated` (`base.py:64`) | untracked errors count as scope-unknown (`:573`) | `records.details_truncated: bool` |
| coverage | `scope_coverage_proven` | `SOURCE_COVERAGE_START/END` → `SOURCE_COVERAGE_RANGE` (`server.py:111-131`); `observed_time_ranges_by_chat` / `first_observed_at` / `last_observed_at` (`base.py:65,67-68`) | adapter-supplied verdict + checkable basis refs (`:1525-1535`), **never** recomputed from bounds | `coverage.coverage_proven: bool \| None`, `coverage.basis_refs: tuple[str, ...]`; optional bounds as detail only |
| coverage | — (evidence detail) | `time_coverage_proven` (`:1639`), declared/observed bounds | bounds alone do not prove absence of internal gaps | carry declared/observed bounds as **descriptive detail**, not as proof; a `coverage_proven=True` claim must also carry non-empty `basis_refs` |
| results | `results_exhausted` | chat adapter only: `matched_count`, `page_end` (`:1414-1416`, `:765-767`) | chat adapter computes `not (page_end < matched_count)` (`:1425`) internally | `results_exhausted: bool \| None` — the gate fact, **not** the chat-specific atoms; a stream adapter may set this from EOF without a match count |
| results | `result_limit_reached` | chat adapter only: `cap_reached` (`:1426`) | `has_more and page_end >= max_messages`; bool from this adapter, `None` allowed from others | `results.cap_has_more: bool \| None` |
| results | — (evidence detail) | `max_messages` (query request), `offset`, `page_size` | request parameters, not observed evidence | `request.max_messages/offset/page_size` |
| results | — (evidence detail) | `can_continue`, `stop_reason` (`:1427`, `:1659`) | derived from the two bools above | do **not** carry; recompute |

### 3.1 correction note (post-review)

Two rows above were wrong in the first draft and are corrected here before
freezing 3.2:

1. **`results_exhausted` must be source-neutral.** The first draft proposed
   carrying `matched_count` and `page_end` as contract fields. A streaming
   adapter has neither and would be forced to fabricate them — a direct
   violation of Evidence-Bounded Claims. The portable bundle carries only
   `pagination_has_more: bool | None` and `cap_has_more: bool | None`. The chat
   adapter keeps its five atoms internally and derives `results_exhausted` and
   `cap_has_more`. Note the two gate facts use different polarities:
   `results_exhausted=True` means pagination is done (pass), while
   `cap_has_more=True` means a confirmed cap omission (fail).
2. **Coverage cannot be recomputed from first/last bounds.** Matching
   declared/observed boundaries say nothing about gaps in between. The bundle
   carries an adapter-supplied `coverage_proven` verdict plus checkable basis
   refs; bounds are descriptive detail. This preserves the stage-2 rule in
   `adapt_completeness()` (`erc/adapter.py:132-147`): `verified` requires
   non-empty `basis_refs` and a verified range inside the query range, never a
   bare string or boolean.

## 4. Tri-state semantics to fix in the spec

| Value | Meaning | Gate |
| --- | --- | --- |
| `True` | A matching row is confirmed withheld by the cap | Fail |
| `False` | Evidence proves no omission caused by the cap | Pass |
| `None` | Cap state cannot be determined | Fail |

Two rules to lock with tests:

1. `matched_count == max_messages` does **not** imply `True`. Current code
   additionally requires `has_more` (`:1426`), i.e. rows beyond the cap.
2. `matched_count < max_messages` does not universally imply `False` for an
   adapter whose source may impose other limits. `False` requires positive
   evidence, not the absence of a known cap.

## 5. Adapter-owned evidence stays out of the portable bundle

These are legitimate adapter facts but belong beside the bundle, not inside it
(SPEC §5): `parser_id`, `parser_version`, `cache_mode`, `parsed_cache_hit`,
`records_scanned_this_call`, `indexed_records_read_this_call`,
`file_hash_passes_this_call`, raw `warnings` / `warning_details`, and any future
QQ- or Telegram-specific fields. The portable bundle carries only what a gate
needs.

## 6. Decisions fixed for 3.2

- **Flat frozen dataclass** with grouped field names, not four nested classes.
  The field count is small and the review explicitly warned against grouping
  for symmetry alone; revisit nesting only if a real extension appears.
- **Serialization is explicit**, not `dataclasses.asdict`: `None` → `null`,
  timestamps as UTC RFC 3339 `Z`, half-open interval `[start, end)` (`:1615`),
  and a missing field is distinct from an explicit `null`. The JSON Schema
  marks each field required / nullable / optional; the Python default encoder
  does not become the protocol.
- `EvidenceRequest` carries only request intent and range (what is asked for).
  `EvidenceBundle` carries observed evidence (what was obtained).
  `IntegrityAssessment` carries gate results. None smuggles a verdict into
  another layer.
- Three engineering rules from the review: adapters never fabricate a value
  for unknown state (unknown stays `None`); the bundle does not store adapter-
  owned detail; a third party needs only `evidence_mcp` public imports to build
  a valid bundle.
