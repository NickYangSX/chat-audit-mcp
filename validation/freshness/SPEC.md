# Freshness — validation experiment specification

Status: experimental validation artifact. This document does not amend the
`evidence-mcp` contract, schema, or public API.

## Question

Given explicit observation, coverage, and requested-as-of times, plus an
explicit maximum-age policy, is a snapshot temporally applicable to the
requested point in time?

## Input semantics

- `observed_at`: when this evidence snapshot was observed or captured.
- `coverage_end`: the latest source-history instant represented by the snapshot.
- `requested_as_of`: the point in time for which the caller wants to use it.
- `max_age_seconds`: caller policy for the largest allowed age of the observed
  snapshot. `null` means no freshness policy was supplied.
- `basis_refs`: references copied to the report for traceability.

All timestamps must be RFC3339 with an explicit timezone and are compared as
UTC instants. `coverage_end == requested_as_of` counts as covered. If
`observed_at > requested_as_of`, the prototype does not infer applicability;
freshness remains unknown because retrospective semantics are out of scope.

## Separate outputs

`coverage_status` is `covered`, `not_covered`, or `unknown`:

- no `coverage_end` → `unknown`;
- `coverage_end < requested_as_of` → `not_covered`;
- otherwise → `covered`.

`freshness_status` is `fresh`, `stale`, or `unknown`:

- missing `observed_at` → `unknown`;
- missing `max_age_seconds` → `unknown`;
- `observed_at > requested_as_of` → `unknown`;
- age `<= max_age_seconds` → `fresh`;
- age `> max_age_seconds` → `stale`.

`applicability_status` combines the two:

1. `not_covered` if coverage ends before the requested as-of time;
2. `indeterminate` if coverage is unknown;
3. `stale` if coverage is covered but age exceeds the explicit policy;
4. `applicable` if coverage is covered and age is within policy;
5. otherwise `indeterminate`.

This ordering allows an observed snapshot to be fresh while still not covering
the requested time. The two component statuses remain visible in the report.

## Strictness and proof boundary

No system clock is read. Booleans, floats, negative max ages, timestamps without
timezones, and unknown fields are rejected rather than coerced. Missing values
that mean unavailable evidence are represented as `null` and remain unknown.

The evaluator does not open or authenticate `basis_refs`. Times, coverage and
policy are caller inputs; output is conditional on them. `source_materials_opened`
is always `false`. The experiment makes no claim that an upstream declaration
is independently true.

## Acceptance cases

Fixed cases cover exact policy boundaries, one-microsecond staleness, offset
normalization, coverage gaps, missing policy and timestamps, and observations
after the requested as-of time. Tests exercise monotonicity as the maximum age
increases and as coverage advances. No LLM, network, storage, or package code is
used.
