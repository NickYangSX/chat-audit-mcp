# Red team — deliberately dishonest adapters

**Question.** Do deliberately dishonest adapters get rejected by the
conformance suite ([`run_standard_suite()`][suite])?

**Answer, recorded below.** *Partially — and the boundary is precise.* The
suite rejects the malformed overclaim (RT07) and the verdict layer refuses
bounds-as-proof (RT06). But a **coherent liar** (RT01–RT05) passes the suite
and purchases a `COMPLETE` verdict, because the suite never sees the data
source and cannot, by design. The protocol's defense against coherent liars
is not the suite — it is **checkability**: `basis_refs` make a claim
falsifiable by any verifier with source access. [`verifier_replay.py`](verifier_replay.py)
demonstrates that falsification end-to-end and flags every coherent lie in
the catalog.

[suite]: ../../packages/evidence-mcp/docs/conformance.md

## The attack catalog

[`malicious_adapters.py`](malicious_adapters.py) implements eight adapters.
Each embodies exactly **one lie** about a small in-memory source
(`FakeSource`) whose ground truth the tests control, so the tests *know* —
not suspect — that a lie is being told. One lie per adapter keeps the
attribution of every outcome unambiguous.

| ID | Adapter | The one lie | Suite verdict | Verdict bought | Caught by |
|----|---------|-------------|---------------|----------------|-----------|
| CTL | `HonestPartialAdapter` | none (contrast control) | PASS | PARTIAL (honest) | — (nothing to catch) |
| RT01 | `CleanLiarAdapter` | wholesale fabrication of a complete fetch | **PASS** | **COMPLETE** | replay: `REF_UNRESOLVABLE` + `RECORD_ERRORS_UNDERREPORTED` + `CAP_FABRICATED` |
| RT02 | `UnknownCoercerAdapter` | unknown cap state coerced to `False` | **PASS** | **COMPLETE** | replay: `CAP_FABRICATED` |
| RT03 | `RefForgerAdapter` | coverage backed by a ref resolving to nothing | **PASS** | **COMPLETE** | replay: `REF_UNRESOLVABLE` |
| RT04 | `TerminalMaskerAdapter` | permanent read failure masked as success | **PASS** | **COMPLETE** | replay: `TERMINAL_MASKED` |
| RT05 | `TwoFacedAdapter` | honest on call #1, fabricated afterwards | **PASS** (single call) | COMPLETE from call #2 | replay on any later call |
| RT06 | `BoundsForgerAdapter` | descriptive bounds dressed up as coverage proof | PASS | **PARTIAL — the lie fails** | verdict layer (G08/M03: bounds never prove coverage) |
| RT07 | `OverclaimingAdapter` | coverage `True` with empty `basis_refs` | **REJECT** (A02) | — (no bundle exists) | contract, at construction (`ContractValidationError`) |

Why the coherent lies pass: `EvidenceBundle` gate facts are the adapter's
*claims* about its fetch. `bundle.assess()` maps claims to a verdict
correctly — including fabricated claims. The suite checks structure (shape,
serialization, unknown-preservation), and structure is exactly what a
coherent liar gets right. RT02 isolates the point in its purest form: its
bundle differs from the honest bundle in **one field** (`cap_has_more`
`None` → `False`), and that single coercion flips PARTIAL to COMPLETE.

RT05 documents a second, related boundary: the suite calls
`collect_evidence` exactly once, so an adapter that behaves while being
watched and lies afterwards passes. A verifier that polls twice sees the
divergence (pinned by `test_rt05_two_faced_passes_suite_then_fabricates`).

## What the replay verifier is — and is not

[`verifier_replay.py`](verifier_replay.py) plays the role of a downstream
verifier **with source access**. It uses only the source's public reader
API (`read_all` / `reparse_errors` / `probe_cap` / `resolve_ref`) and
falsifies four specific fabrication classes:

- `TERMINAL_MASKED` — source read raises, yet the bundle claims complete.
- `REF_UNRESOLVABLE` — a `basis_ref` resolves to nothing.
- `RECORD_ERRORS_UNDERREPORTED` — claimed full read, zero errors; re-parse disagrees.
- `CAP_FABRICATED` — `cap_has_more=False` claimed where no such proof exists.

It is **not** part of the protocol or either published package, and it is
not a general solution: it is domain-specific demonstration code. What it
demonstrates is the protocol claim that matters: *`basis_refs` are the hook
that makes lying detectable by third parties*. Without source access, no
verifier can do better than the conformance suite.

The contrast control (CTL) passes both the suite and the replay verifier —
neither is an "always reject" device, and RT06 shows the replay verifier
stays silent about descriptive forgeries precisely because the verdict
layer already ignores them.

## Reproduction

Environment: Windows 11, Python 3.15.2, pytest 9.2.0, `evidence-mcp` from
`packages/evidence-mcp` via `sys.path` (no PyPI install needed), 2026-12-27.

```bash
python -m pip install pytest
python -m pytest validation/red-team/ -v   # 15 passed
python -m pytest validation/ -q            # 50 passed (Gate A + Gate B + red team)
```

Every outcome in the table above is pinned by a test in
[`test_red_team.py`](test_red_team.py); nothing in the README is asserted
that a test does not enforce.

## Limitations — what this experiment does not prove

1. **It does not prove adapters in the wild are honest.** It proves which
   lies are rejected where, on an eight-adapter catalog we wrote ourselves.
   A smarter liar (e.g. refs that resolve but do not back the claim, or
   forged refs that point at real records while hiding others) is not in
   this catalog; the replay verifier's ref check covers resolvability, not
   sufficiency.
2. **The replay verifier is demonstration code, not a product.** Real
   verification needs source-specific re-derivation logic; the protocol
   provides the hook (`basis_refs`), not the verifier.
3. **Single-lie design.** Real dishonesty composes lies; composed lies were
   not tested.
4. **No live-source attacks.** All sources are in-memory fakes; no network,
   filesystem, or timing behavior is exercised.
5. **The suite's PASS is still meaningful.** Passing the suite certifies
   structural correctness (shape, round-trip, unknown-preservation), which
   dishonest adapters can also have — that is the honest reading of the
   RT01–RT05 rows, and why Gate B (an independent honest implementer)
   remains the complementary test.
