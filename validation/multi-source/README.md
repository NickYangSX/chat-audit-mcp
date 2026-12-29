# Multi-source reconciliation experiment

This validation-only prototype tests the boundary between multiple source
adapters. It is not a change to the frozen protocol or package API.

The implementation is split into `coverage_merge`, `dedup`, and
`conflict_detect`, then applies a declarative decision table. It preserves
half-open coverage gaps, merges only verified explicit dedup keys, and reports
value, coverage, and key-collision conflicts with source and field references.
Unknown `shared_underlying_source` lineage never earns independent
corroboration or authority preference. A preferred higher-authority value is
reported as a qualified source report; it does not erase `CONFLICTING` or
change the original judgment.

The complete fixture bundle (inputs and expected outcomes) is checked against
the local [`case.schema.json`](fixtures/case.schema.json) before evaluation.
Tests enumerate all 288 decision states and use Hypothesis for interval-union
and dedup invariants. The focused suite currently has 27 passing tests.

```bash
python -m pytest validation/multi-source -q
```

The real dual-export smoke is recorded in [`DUAL_EXPORT_SMOKE.md`](DUAL_EXPORT_SMOKE.md).
It used two authorized exports of the same conversation plus real QQNT `rowid`
keys as the verified dedup-key mapping; 3/3 cases matched expectation. The
exports stay local and are not part of the test fixtures or repository history.
