# Multi-source reconciliation — validation experiment

Status: experimental validation artifact. The input fields in this directory
are not part of the frozen `evidence-mcp` wire schema. No package API or
protocol version is changed here.

## Scope

One case evaluates one `exists` or `absent` claim against an explicit set of
required sources and one half-open requested interval `[start, end)`. It keeps
three operations independent: `coverage_merge`, `dedup`, and
`conflict_detect`. A generated decision table maps the resulting normalized
state to one judgment and one reason.

## Input declarations

- `required_sources` defines the source set needed for an absence claim. A
  required source missing from the case is an evidence gap, not an input error.
- Each source has `coverage_status`, `coverage_verification_status`, and
  `coverage_intervals`. `complete` is usable only when its status is `verified`
  and the normalized intervals cover the whole requested range.
- `shared_underlying_source` is an opaque lineage ID. Equal non-null IDs mean
  the adapters declare a shared underlying snapshot. `null` means the
  relationship is unknown; it is never treated as independent.
- `authority_rank` is caller policy, with larger values meaning higher
  authority. It is used only to emit a qualified preferred-source report for a
  value conflict; it never erases the conflict or satisfies the original claim.
- Observations carry an explicit `dedup_key`, `dedup_key_scheme`, and
  `dedup_key_status`. Only a key marked `verified` under the same scheme can
  merge rows. Missing or declared-only keys leave rows separate and report
  uncertainty. A verified-key collision between different assertions retains
  both rows and becomes a conflict.

All status and lineage declarations are inputs. This experiment does not open
source files. Without an independent source checker, a declared `verified`
status is still an upstream assertion.

## Three pure functions

1. `coverage_merge(intervals)` sorts and unions half-open intervals. Overlapping
   and adjacent intervals coalesce; gaps remain visible. The union is
   descriptive and never substitutes for checking each required source.
2. `dedup(observations)` merges only verified keys with identical assertions.
   Heuristic or unknown keys cannot cause a merge. Over-dedup collisions remain
   visible and keep the original rows.
3. `conflict_detect(...)` emits locatable `value_conflict`,
   `coverage_declaration_conflict`, and `dedup_collision` findings. Each
   finding identifies its source IDs and field. Conflict findings use the
   existing `VerificationStatus.CONFLICTING` value.

For value conflicts, a unique highest-ranked source can produce a
`preferred_source_report_only` record if every involved source has a declared
lineage ID. The original judgment remains `INDETERMINATE`, and the conflict
stays in the report. Unknown lineage disables that preference.

## Decision table

The normalized decision state has six dimensions:

```text
claim kind: exists | absent
all required sources complete: false | true
relevant witness: none | verified | candidate
relevant conflict: false | true
dedup state: resolved | unknown | collision
authority state: not_applicable | unique | not_unique | lineage_unknown
```

The finite product has 288 states. `DECISION_RULES` is declarative; the test
expands every state and fails if zero or multiple rules match. The table is a
total function: each normalized state has exactly one judgment and reason.

| Priority | State | Judgment | Reason |
|---:|---|---|---|
| 1 | conflict + unique authority preference | `INDETERMINATE` | `conflict_authority_preference_is_qualified_only` |
| 2 | conflict + other authority state | `INDETERMINATE` | `conflicting_sources` |
| 3 | no conflict + exists + verified witness | `SATISFIED` | `verified_witness` |
| 4 | no conflict + absent + verified witness | `UNSATISFIED` | `counterexample_found` |
| 5 | no conflict + candidate | `INDETERMINATE` | `unverified_candidate` |
| 6 | no conflict + all required sources complete + no witness/candidate | Exists: `UNSATISFIED`; absent: `SATISFIED` | `no_witness_in_complete_scope` |
| 7 | otherwise | `INDETERMINATE` | `required_sources_incomplete_or_unknown` |

There is no majority vote. Source disagreement does not become
`UNSATISFIED`; the judgment remains indeterminate and the report localizes the
conflict.

## Test properties

- Half-open interval union is permutation-invariant, idempotent, and preserves
  gaps.
- Verified dedup is permutation-invariant; unverified keys never merge rows.
- An incomplete/missing required source never satisfies `absent`.
- `exists` is never satisfied without a verified witness.
- Removing either member of one isolated conflict pair removes that pair's
  conflict. With three or more sources, other pairs may still conflict.
- Same underlying source IDs do not count as independent corroboration;
  missing lineage leaves independence unknown.
- A conflict never resolves to a satisfied or unsatisfied judgment. A unique
  authority preference is qualified and traceable only.
- Each conflict report carries source IDs, field, and the conflicting values
  or coverage intervals. Findings use the existing
  `VerificationStatus.CONFLICTING` value; coverage conflicts remain
  `INDETERMINATE`.

## Proof boundary and remaining smoke

Reports always include `verification_scope: internal_consistency_only` and
`source_materials_opened: false`; tests assert that no `source_verified` claim
is emitted. Fixtures are validated by the local JSON Schema before evaluation.

The real dual-export smoke is separate from CI and has not been run: it needs
two authorized exports of the same conversation and a user-confirmed mapping
for the cross-format dedup key. Raw exports must stay local and must not be
committed. Synthetic fixtures cannot close this item.
