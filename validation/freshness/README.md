# Freshness experiment

This local validation experiment separates temporal coverage from snapshot age.
It requires explicit `observed_at`, `coverage_end`, `requested_as_of`, and an
optional caller-supplied `max_age_seconds` policy. It never reads the current
system time and does not change the released protocol or package versions.

The report returns both `coverage_status` and `freshness_status`, then derives
`applicability_status`. For example, an observation can be fresh under the
declared age policy while its coverage still ends before the requested as-of
time. A missing time or missing policy stays unknown.

The evaluator copies `basis_refs` but never opens referenced material;
`source_materials_opened` is always `false`. Results are conditional on caller
inputs. Full semantics are in [`SPEC.md`](SPEC.md).

Run the focused tests from the repository root:

```bash
python -m pytest validation/freshness -q
```

Fixed synthetic inputs are in [`fixtures/cases.json`](fixtures/cases.json).
