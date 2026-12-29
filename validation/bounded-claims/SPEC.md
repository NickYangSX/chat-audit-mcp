# Bounded Claims — validation experiment specification

Status: experimental validation artifact. This document does not amend the
`evidence-mcp` 0.1.0 contract, schema, or public API.

## Question

Given a conservative interval for the number of distinct matching entities,
which `at_least(k)`, `exactly(k)`, and `at_most(k)` claims follow from it?

## Input model

A case supplies:

- a universe coverage status and references;
- entity rows with a caller-provided canonical `entity_id`, match assessment,
  assessment status, and optional evidence references;
- one or more count claims.

`entity_id` equality is exact and case-sensitive. The caller must define a
stable identity suitable for the counted thing. The evaluator does not infer
identity from names or merge similar entities.

Match assessments are `confirmed`, `possible`, `ruled_out`, and `unknown`.
Assessment statuses are `verified`, `declared_only`, and `conflicting`.
Only a `verified` `confirmed` row contributes to the lower bound. A row can be
excluded from the upper bound only when it is both `verified` and `ruled_out`.
Declared, conflicting, possible, and unknown rows remain possible matches.

Repeated rows with the same entity ID and same assessment are collapsed into
one entity; their references are combined. Repeated IDs with different match
or assessment statuses are rejected as conflicting input. A verified entity
assessment must include at least one basis reference.

The universe coverage statuses are `verified_complete`, `declared_only`,
`unknown`, and `conflicting`. A finite upper bound is derived only for
`verified_complete`, which also requires at least one universe basis reference.
Other statuses produce an unknown upper bound (`null`). A complete empty
universe therefore yields `[0, 0]`.

## Bounds

Let `E` be the distinct entity rows after exact-ID deduplication.

```text
L = count(e in E where e.match_status == confirmed
                    and e.assessment_status == verified)

U = count(e in E where not (e.match_status == ruled_out
                            and e.assessment_status == verified))
    if universe.coverage_status == verified_complete
    otherwise unknown
```

`U` is inclusive and must be at least `L`. A malformed or contradictory input
raises `BoundedClaimsInputError`; it does not produce a judgment.

## Judgment rules

The count interval is inclusive `[L, U]`; `U = null` means no finite upper
bound has been established.

| Claim | Supported | Refuted | Otherwise |
|---|---|---|---|
| `at_least(k)` | `L >= k` | finite `U < k` | `indeterminate` |
| `exactly(k)` | `L = U = k` | finite interval excludes `k` | `indeterminate` |
| `at_most(k)` | finite `U <= k` | `L > k` | `indeterminate` |

All thresholds and bounds are non-negative integers. Booleans, floats, negative
values, unknown operators, and unknown input fields are rejected; values are
never silently coerced.

## Output and proof boundary

The report contains the derived interval, its references, a judgment and reason
for each claim, and `source_materials_opened: false`. Basis references are
copied for traceability only. The evaluator does not open or authenticate
referenced files and cannot establish that a caller's `verified_complete` or
entity assessments are true. Judgments are conditional on those inputs.

## Acceptance cases

The fixed fixture covers finite and unknown upper bounds, exact/threshold
boundaries, duplicate identities, unverified candidate rows, verified
exclusions, a complete empty universe, and malformed/conflicting input. Tests
also exercise interval monotonicity. No LLM, network, storage, or package code
is used.
