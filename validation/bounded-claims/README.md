# Bounded Claims experiment

This validation-only prototype evaluates count claims against a conservative
inclusive interval `[L, U]`. It extends the existing EXISTS / ABSENT idea with
`at_least(k)`, `exactly(k)`, and `at_most(k)` without changing the released ERC
protocol or either package version.

`L` counts distinct entities that the input marks both `confirmed` and
`verified`. `U` is finite only when the caller supplies a `verified_complete`
universe inventory. Within that inventory, only a `verified` `ruled_out` entity
is removed from the set of possible matches. If universe coverage is declared,
unknown, or conflicting, the report uses `upper_bound: null`.

The evaluator only checks the supplied structure and applies interval rules.
It does not open basis references or independently verify source material;
`source_materials_opened` is always `false`. References and status labels remain
caller assertions, so the result is conditional on them. See [`SPEC.md`](SPEC.md)
for the full input and judgment rules.

Run the focused tests from the repository root:

```bash
python -m pytest validation/bounded-claims -q
```

The tests use fixed synthetic cases in [`fixtures/cases.json`](fixtures/cases.json),
including duplicate IDs, unverified rows, missing finite upper bounds, empty
complete universes, and interval boundary cases.
