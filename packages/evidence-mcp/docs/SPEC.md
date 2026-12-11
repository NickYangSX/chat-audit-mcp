# Evidence-Bounded Claims specification

Version: 0.1.0 — Draft Design Contract

Status: draft. The core semantics (five gates, tri-state result cap,
EXISTS/ABSENT asymmetry, ordered overall-status derivation, receipt proof
boundary) are frozen for 0.1.0, but this is not yet a mature external standard.
Source-type coverage levels and semantic sufficiency rules are still evolving.

This document defines the design contract of `evidence-mcp`: what evidence a
system must hold, what claims it is then permitted to make, and how those
claims are represented. It is domain-neutral. It says nothing about chat,
QQ, Telegram, email, or any particular source format.

The normative interface and wire format live in
[`evidence-mcp-protocol.md`](evidence-mcp-protocol.md) and the two JSON
Schemas ([`evidence-mcp.schema.json`](evidence-mcp.schema.json),
[`erc.schema.json`](erc.schema.json)). This document is the layer above them:
it states the *principles and proof responsibilities* those interfaces encode.

The single governing rule:

> **A system may make no claim that exceeds the evidence it actually holds.**

An unknown stays unknown. A gap is reported, not filled. A declaration is
downgraded, never silently promoted.

## 1. The two layers

`evidence-mcp` assesses completeness at two distinct layers. Keep them
separate; conflating them is the most common way a system overclaims.

| Layer | Name | Question it answers | Output |
| --- | --- | --- | --- |
| Lower | Completeness gates | Did *this retrieval* obtain its result completely? | `IntegrityAssessment` (five source-agnostic gates) |
| Upper | ERC propositions | Does the evidence *suffice* to assert a proposition about the source? | `OverallStatus` + obligations (`run_judgment`) |

The lower layer is a fact about a fetch. The upper layer is a judgment about a
claim. The bridge between them is `adapt_completeness()`, which is deliberately
conservative: a completeness fact can only *downgrade* an ERC declaration to
`declared_only` / `unknown`; it can never manufacture a `verified` status.

A complete lower-layer result is necessary but not sufficient for an upper-layer
`verified` status. `adapt_completeness()` marks coverage `verified` only when,
in addition to a clean assessment, the caller supplies checkable gate inputs —
exhausted pagination, zero parse errors, non-empty basis references, and a
verified range inside the query range. A bare `completeness_basis` string from
the lower layer is intentionally ignored as proof.

## 2. Evidence-bounded claims

The core mapping. Each row states the minimum evidence required and the maximum
claim that evidence licenses. Claiming beyond the right column is a violation
of this specification.

| Evidence held by the system | Claim it may make | Claim it must not make |
| --- | --- | --- |
| Source scan reached its defined end (`source_exhausted`) | The source was scanned to its end | The source platform exported all of its history |
| Zero in-scope and unknown-scope record errors (`record_errors == 0`) | No relevant record errors were found in this request | The source contains no malformed records anywhere |
| Requested scope is covered by declared and observed evidence (`scope_coverage_proven`) | The current scope-coverage check passed | The interval contains no internal gaps |
| Pagination exhausted, no confirmed result-cap omission (`results_exhausted`, `result_limit_reached = false`) | Result retrieval passed under the current retrieval contract | Every matching record in existence was returned |
| No proof of a complete platform export | Platform history completeness remains `unknown` | All historical records on the platform were retrieved |
| A valid witness matching the proposition | The existence proposition may be `satisfied` | — |
| No witness, but scope/query not proven | The proposition is `indeterminate`, not `unsatisfied` | Absence of the thing being searched for |

The last two rows capture the EXISTS / ABSENT asymmetry (§4).

## 3. The five completeness gates (lower layer)

`assess_completeness()` accepts five gate inputs. A result is complete only
when **all five** are satisfied. An unknown input is `false`: absence of
evidence is never treated as proof.

| Gate input | Satisfied when | Failure category |
| --- | --- | --- |
| `source_exhausted: bool` | `True` | `source_scan_incomplete` |
| `record_errors: int` | `== 0` | `record_errors` |
| `scope_coverage_proven: bool` | `True` | `scope_coverage_unproven` |
| `results_exhausted: bool` | `True` | `result_page_not_exhausted` |
| `result_limit_reached: bool \| None = None` | `False` only | `result_limit_reached` |

Rules that implementations must preserve:

1. `record_errors` is a count, the sum of in-scope and unknown-scope errors.
   Errors proven out of scope do not count; unknown-scope errors do.
2. Declared coverage and observed bounds are two separate pieces of evidence
   that jointly support the single `scope_coverage_proven` gate. Neither alone
   is sufficient, and observed first/last bounds are a necessary boundary, not
   a sufficient condition for absence of internal gaps. Because a boolean says
   only that the check passed, an adapter should retain a structured coverage
   evidence object (requested range, declared range, observed first/last,
   pagination state, gap checks, normalization version) in its own source
   detail. The boolean is a judgment; the evidence object is the basis.
   Adapters must state what level of continuity a source can actually prove —
   boundary coverage cannot be presented as proof of no internal gaps.
3. `result_limit_reached` is **tri-state**, and the general "unknown is false"
   rule does not rescue it: this gate passes only on a *proven* `False`.
   - `False` — proof that no omission was caused by a cap; the gate passes.
   - `True` — a confirmed cap omission (`result_limit_reached` category, basis
     `result_limit_reached`).
   - `None` — the cap state is unknown (`result_limit_reached` category, basis
     `result_limit_unknown`). Unknown must never be treated as `False`.
   The default is `None` so a caller that does not evaluate the cap cannot
   accidentally claim completeness. Both `True` and `None` fail the gate.
4. Pagination and the result cap are separate gates. Exhausting pages does not
   clear a confirmed cap, and vice versa.
5. Failure categories have a fixed evaluation order — `record_errors`,
   `source_scan_incomplete`, `scope_coverage_unproven`, `result_limit_reached`,
   `result_page_not_exhausted`, `complete`. `completeness_category` reports the
   single primary category selected by this order; it is not an exhaustive
   list of concurrent problems.

### Three distinct completeness concepts

The following concepts are separate and must not be collapsed or promoted
into one another. Passing one never upgrades another.

| Concept | Question | Who can establish it |
| --- | --- | --- |
| Retrieval completeness | Was *this request* fetched completely (all five gates)? | The completeness assessment (`assess_completeness`) |
| Scope completeness | Is the declared/observed source coverage sufficient for the requested interval? | The `scope_coverage_proven` gate, with adapter coverage evidence |
| Source-history completeness | Does the source itself contain all of its history? | Generally not self-provable by a file/export adapter; stays `unknown` |

A complete export can establish retrieval completeness and scope completeness
for a request while leaving source-history completeness explicitly unknown.
This is why a `complete` lower-layer assessment is necessary but not sufficient
for an upper-layer `verified` status (§1).

### Status fields and their meaning

| Field | Contract |
| --- | --- |
| `fetch_status` | `complete`, `partial`, `failed`, or `denied` |
| `is_truncated` | `true` for a computed `partial` assessment (any failed gate); `false` for `failed` and `denied` terminal states, which produced no usable result. It is a broad incompleteness signal, not proof that a message was cut by a result cap. |
| `complete_for_requested_scope` | `true` only for a fully complete assessment; always `false` for terminal states |
| `completeness_category` | Stable, source-neutral primary failure category |
| `completeness_basis` | Adapter-owned detail code. Adapters map a category to a precise, domain-specific label via `BasisLabels`. |

Source-specific evidence (declared ranges, observed bounds, cursor state, parse
counts) must remain in an adapter-owned structure beside the portable result.
It must never be hidden behind the category label.

## 4. ERC propositions (upper layer)

ERC judges a `Proposition` of type `EXISTS` or `ABSENT` against an
`EvidenceDeclaration`. The compiler assigns obligations and their fatality;
fatality is never accepted from a caller and never recomputed downstream.

| Proposition | Compiled obligations (all fatal) |
| --- | --- |
| `EXISTS` | `EXISTENCE_WITNESS` |
| `ABSENT` | `COVERAGE_VERIFIED`, `QUERY_COMPLETE`, `COUNTEREXAMPLE_ABSENT` |

The asymmetry is deliberate and must not be symmetric:

- **EXISTS** needs one valid witness. An unproven scope does **not** turn a
  missing witness into `unsatisfied`; it stays `indeterminate`.
- **ABSENT** needs positive proof of coverage, a complete query, and no
  counterexample. Anything short of that is `indeterminate` — never
  `satisfied`. This is why a weak search cannot manufacture an ABSENT result.

`run_judgment()` composes three pure stages with no I/O and no LLM:

1. `compile_requirement()` — proposition to fixed obligation set.
2. `validate_evidence()` — screen candidate evidence for valid witnesses.
3. `evaluate_obligations()` — judge each obligation against declaration and screen.

Evidence validation answers four distinct questions; they must not be treated
as one. `validate_evidence()` implements them as follows:

| Question | Mechanism |
| --- | --- |
| Is the evidence structurally valid? | Input type and field validation; span within quote |
| Is the evidence from the required source? | `claim_source.snapshot_id == snapshot_id` |
| Does the evidence match the proposition? | Mechanical `kind/field/value` match (`_matches`) |
| Is the evidence sufficient to support the claim? | `quote_verified` and `claim_verified` flags |

A valid witness must satisfy all of the above. Evidence that matches the
proposition mechanically but fails a verification condition becomes a
*candidate*, not a witness: it does not support EXISTS, and it blocks ABSENT
from becoming `satisfied`. Semantic matching (whether a quote truly supports a
claim) may be assisted by a model, but the acceptance rule is deterministic and
auditable. Existence of a record alone never proves a proposition about it.

Overall status is derived by fixed ordered rules (`derive_overall()`, first hit
wins, LLM never participates):

| Condition (in order) | Overall status |
| --- | --- |
| Any fatal obligation is `fail` | `unsatisfied` |
| Any fatal obligation is `unknown` | `indeterminate` |
| All obligations are `pass` or `not_applicable` | `satisfied` |
| Otherwise | `partially_satisfied` |

A receipt (`build_receipt` / `verify_receipt` / `replay_judgment`) carries the
protocol, normalization, rules, judge, adapter, and verifier versions together
with digests and execution fingerprint, so a judgment can be replayed and
checked for integrity. Receipt verification is integrity verification, not a
claim that the underlying facts were independently true.

## 5. Adapter responsibilities

This library does no I/O. It reads no files, calls no APIs, and knows nothing
about what a record means. The host adapter owns all source semantics and must:

- normalize request boundaries before assessing scope coverage;
- define what "source exhausted" means for its source (EOF of a file, end of a
  cursor walk, completion of a page set);
- count skipped or malformed records and classify them as in-scope,
  out-of-scope, or unknown; never silently drop an unknown-scope error;
- prove both declared and observed coverage of the requested interval;
- treat pagination and safety caps as separate gates;
- return source-specific bounds and failure details beside the portable result;
- keep source-history completeness separate from requested-scope completeness;
- preserve the original assessment across pages — a logical query is not
  complete until continuation is exhausted;
- supply checkable gate inputs to `adapt_completeness()` when claiming ERC
  coverage is `verified`; otherwise accept `declared_only`.

Authorization, provenance, audit logging, data retention, and source semantics
belong to the adapter or host. This library does not provide them and does not
claim to.

## 6. Compliance checklist

An implementation conforms to this specification when:

- [ ] All five gates are evaluated; an unknown boolean gate input does not pass.
- [ ] `result_limit_reached` is tri-state: only a proven `False` passes; `None`
      and `True` both fail, and `None` is never treated as `False` (§3).
- [ ] `is_truncated` follows the status rules in §3, including `false` for
      terminal `failed` / `denied`.
- [ ] `completeness_category` uses the fixed evaluation order and is reported
      as the single primary category.
- [ ] Source-specific evidence stays beside, not inside, the portable result;
      structured coverage evidence is retained and its continuity level is
      stated (§3).
- [ ] Retrieval, scope, and source-history completeness are kept distinct;
      source-history completeness is not auto-promoted (§3).
- [ ] `adapt_completeness()` only produces `verified` coverage with checkable
      inputs; a bare basis string is ignored.
- [ ] Evidence validation distinguishes structure, source, match, and
      sufficiency; unverified candidates never become witnesses (§4).
- [ ] The EXISTS / ABSENT asymmetry of §4 is preserved.
- [ ] Overall status follows the fixed ordered rules with no LLM participation.
- [ ] No claim in the adapter's output exceeds the evidence rows in §2.

## References

- Design rationale: `chat-audit-mcp/docs/completeness-article.md`, section 6
  (Evidence-Bounded Claims).
- Interface contract: [`evidence-mcp-protocol.md`](evidence-mcp-protocol.md)
- Wire schemas: [`evidence-mcp.schema.json`](evidence-mcp.schema.json),
  [`erc.schema.json`](erc.schema.json)
- Reference implementation: `packages/evidence-mcp/src/evidence_mcp/`
