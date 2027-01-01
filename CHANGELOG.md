# Changelog

## 0.1.3 — additive one-step wire-dict entry points

Package version bumped 0.1.2 → 0.1.3. Rules and judge versions stay 0.1.1 and
wire schema URNs stay `urn:evidence-mcp:*:0.1.0`: no judgment outcome, gate
semantics, or schema changed. This release ships work that landed on `main`
after the `evidence-mcp-v0.1.2` tag, so the in-repo 0.1.2 and the published
0.1.2 had diverged; 0.1.3 realigns them.

- **One-step entry points** (`d958c5e`): `judge_from_dict(requirement,
  declaration, evidence, snapshot_id)` and `receipt_from_dict(requirement,
  declaration, evidence, snapshot_id, input_snapshot_ref)` in
  `evidence_mcp.erc.models`. They compose the existing strict `from_dict`
  parsers with the existing pure functions (`judge` / `build_receipt`) and
  fill in **no** defaults: a missing `basis_refs`, a missing `gaps`, or an
  unknown field still raises `ERCValidationError`, and `None` gate values stay
  `None` rather than being downgraded. Deliberately **not** added to
  `erc.__all__`, so the frozen public surface is unchanged; import them from
  `evidence_mcp.erc.models`. Inputs must be wire dicts — model instances still
  go through `run_judgment`.
- **Non-normative note in `contract.md`** (`6577b1d`, prose only): records that
  the library also accepts `terminal_status=FetchStatus.PARTIAL` (used by
  `chat-audit-mcp` on the `MAX_MESSAGES_REACHED` path), that this path is not
  part of the frozen contract, that its semantics are undecided, and that
  implementers may reject it. The `failed` / `denied` rules are untouched.
- **PyPI badge** in the package README (`36e260f`).

Test record: `docs/test-records/evidence-mcp-one-step-entry-0.1.3.md`
(18 tests + 44 subtests in the new file; package suite 215 passed + 99
subtests; full repository suite 747 passed + 170 subtests, no regression).

## 0.1.2 — evidence-mcp rules 0.1.1 (P0 refinements + terminal-status documentation)

Package version bumped 0.1.0 → 0.1.2 (0.1.1 skipped; rules and judge versions
are 0.1.1). Three "say exactly what was proven" refinements from the
2026-12-29 internal review, plus documentation alignment from the 2026-12-30
external review. Judgment outcomes, gate semantics, and the 48-combination
gate enumeration are unchanged (re-verified); wire schema URNs stay
`urn:evidence-mcp:*:0.1.0` and all changes are additive or prose-only.

- **Reason code**: `ReasonCode.NO_WITNESS_IN_COMPLETE_SCOPE` — the
  EXISTENCE_WITNESS branch with verified coverage AND a complete query
  previously reported `scope_unproven`; it now reports the dedicated code.
  `erc.schema.json` enum 8 → 9; per `erc-p0-plan.md` the rules and judge
  versions bump to 0.1.1, and version-mismatched receipts replay as
  `JUDGE_VERSION_UNAVAILABLE` by design.
- **Deficiency list**: `IntegrityAssessment.deficiencies` — every unsatisfied
  gate in fixed gate order (cap splits `result_limit_reached` /
  `result_limit_unknown`), empty iff complete; terminal paths list the terminal
  failure. Additive: `to_dict()` gains the key, the integrity schema declares
  it optional (legacy 5-key payloads remain valid), and `chat-audit-mcp`
  exposes it in both success and failure envelopes plus the
  `get_messages_by_range` docstring.
- **Verified boundary (prose only)**: `verified` coverage means the
  checkable inputs hold under the rules — rule-level verification, not an
  independent audit of the source. Stated in `adapt_completeness()` /
  `CoverageVerification` docstrings and `contract.md` §Coverage proof rule.
- **Terminal status (documentation only)**: `contract.md` now states that
  `failed` / `denied` short-circuit before any gate is evaluated: the four
  required gate arguments have no defined `False` vs `None` value on a
  terminal path, `is_truncated` and `complete_for_requested_scope` are
  `false`, and `deficiencies` lists only the terminal failure. Aligns
  peripheral docs with `SPEC.md` §3.

Test record: `docs/test-records/evidence-mcp-p0-refinements-0.1.1-rules.md`
(629 passed + 126 subtests, 12 new; schema new/complete/legacy all valid).
Release verification: 729 passed + 126 subtests across main package,
subpackage, and `validation/`; all CI checks green.

## 0.5.3 — 2026-12-29 (Tool description completeness)

Documentation and metadata release improving the machine-readable tool
descriptions for the two data-retrieval tools. No five-gate, ERC judgment,
signature, or MCP handler behavior changed; tool schemas and wire format are
unchanged. The version bump is visible to MCP clients via
`src/chat_audit_mcp/__init__.py` (0.5.3).

- **Tool descriptions**: expanded `list_allowed_chats` and
  `get_messages_by_range` docstrings to document configuration prerequisites,
  every parameter and its bounds, pagination cursor binding and lifetime,
  return fields, failure codes, and the honest interpretation of empty results
  and `complete_for_requested_scope` (zero results does not prove absence;
  a complete local export does not prove full platform history).
- **Version markers**: synced 0.5.2 → 0.5.3 in README (zh + en), `server.json`,
  `CITATION.cff`, and `PROTOCOL.md`. `evidence-mcp` remains 0.1.0.
- **CI / docs**: added a validation workflow and updated local test tooling
  notes for the checkout-based protocol package.

## 0.5.2 — 2026-12-27 (MCP Registry metadata and validation records)

Documentation and metadata release preparing the official MCP Registry entry.
No five-gate, ERC judgment, signature, or MCP handler logic changed. Note that
`src/chat_audit_mcp/__init__.py` is the single version source read by hatch and
by the MCP server initialization info, so clients will see version `0.5.2`;
this is a visible version bump, not a silent metadata-only edit.

- **PyPI ownership marker (README zh + en)**: added
  `<!-- mcp-name: io.github.NickYangSX/chat-audit-mcp -->` at the top of
  `README.md`, matching `server.json`'s `name` exactly. Required by the
  official MCP Registry to verify PyPI package ownership.
- **Machine-entry metadata**: added `server.json` (draft Registry entry for
  `io.github.NickYangSX/chat-audit-mcp` at 0.5.2, PyPI `registryBaseUrl`,
  `uvx` runtimeHint, `stdio` transport; registers only the runnable main
  package, not the `evidence-mcp` dependency library), `AGENTS.md`
  (repository collaboration guide, not Registry discovery metadata), and
  `CITATION.cff` (CFF 1.2.0). Both JSON/YAML files validated locally against
  their official schemas before release.
- **Protocol documentation clarifications**: seven prose-only clarifications
  in `packages/evidence-mcp/docs/contract.md` and `conformance.md`, answering
  RT-1-1 through RT-1-7 from the blind-LLM ambiguity log (including the
  `declared_*` example bug). No normative rules, wire schema, version, or
  package code changed; `evidence-mcp` stays at 0.1.0.
- **Validation records**: added `validation/red-team/` (dishonest-adapter
  attack catalog and verifier-side replay) and `validation/blind-llm/`
  (isolated LLM implementer run 1, 9 ambiguity notes, 7 fixed) plus their
  status/navigation entries in `validation/README.md` and `PROTOCOL.md`.
  Gate B still awaits a real external human implementer.
- **Version markers**: synced 0.5.1 → 0.5.2 in README (zh + en),
  `PROTOCOL.md`, `docs/test-records/README.md`, and `CITATION.cff`.
- **Not done in this release**: no official MCP Registry publication, no
  Glama submission, no GitHub About/Topics change. Those are separate
  external directory steps following the PyPI release.
- **2026-12-27 directory follow-up** (commit `1eecbff`): added
  `.github/workflows/registry-publish.yml` (manual GitHub OIDC publication)
  and `glama.json`; published `io.github.NickYangSX/chat-audit-mcp` 0.5.2
  to the official MCP Registry (`active`, `isLatest`); updated GitHub About,
  homepage, and topics. PyPI ownership marker and `mcp-name` match verified.

## 0.5.1 — 2026-12-24 (documentation sync and PyPI release)

Documentation-only release. No five-gate, ERC judgment, signature, or MCP logic
changed. `evidence-mcp 0.1.0` and `chat-audit-mcp 0.5.1` are both published on
PyPI; tag `v0.5.1` and the GitHub Release were published on 2026-12-24.

- **README (zh + en)**: removed stale claims that `evidence-mcp` was unpublished
  and that source installs must always install the local subpackage first.
  Option A ("install from PyPI") is recommended and Option B is scoped to
  development / local checkouts. Updated the "reusable completeness library"
  section to describe ERC P0, the portable adapter contract, the conformance
  standard, and the three reference adapters, with links to their public docs
  and schemas.
- **Tests docs (README zh + en, test-record index)**: aligned with 0.5.0 CI,
  which uses `python -m pytest tests -q` and declares `pytest>=8.0` in the dev
  extra. Replaced the stale "no pytest required" / "historical pytest output"
  statements and the 2026-12-11 test counts with the current gauge explanation
  and a pointer to the test-record index. Historical records are unchanged.
- **Badge**: fixed a full-width `？` in the M8ven badge URL.
- **Status line (zh + en)**: replaced the outdated "experimental scaffold" label
  with "maintenance mode, public protocol validation", clarifying that
  `evidence-mcp 0.1.0` is a published protocol and `chat-audit-mcp 0.5.1` is
  its reference adapter awaiting external independent implementation (Stage 4
  Gate B). The solo / no-SLA / local-read-only boundary statements are kept.
- **README (zh + en)**: added a "Participating in protocol validation (Stage 4
  Gate B)" entry point with links to the independent-implementer task package
  and the four public documents, so external implementers can find the contract
  without reading this repository's source.
- **Version markers (README zh + en, test-record index)**: aligned with the
  released `0.5.1`; `src/chat_audit_mcp/__init__.py` remains the single source
  of truth read by hatch and every module.
- **2026-12-14 initial doc sync**: bumped 0.5.0 → 0.5.1 after the README's two
  version markers were found stale at 0.4.1; refreshed the `evidence-mcp`
  README PyPI note (was "not published yet", now states 0.1.0 is live).
- **Stage 4 note**: validation work (Gate A RAG FTS5 adapter, Gate B preparation)
  lives under `validation/` and is not part of either published package.

## 0.5.0 — 2026-12-13 (stage 3 complete + CI release fix)

First release of the protocolized package layout: `chat-audit-mcp` 0.5.0 depends
on the standalone `evidence-mcp` 0.1.0. Contains stages 3.1–3.5 (portable
contract, conformance suite, three reference adapters) on top of the stage 2
tri-state completeness fix. No five-gate, ERC judgment, signature, or MCP logic
changed.

- **CI fix**: all four workflows now run `python -m pytest tests -q` instead of
  `unittest discover`, so the pytest-based contract/conformance/determinism
  tests actually execute. Added `pytest` to both dev extras and `jsonschema` to
  the `evidence-mcp` dev extra.
- **Version**: main package bumped 0.4.1 → 0.5.0 to match the `v0.5.0` tag.

## Unreleased — 2026-12-11 (stage 3.4–3.5 reference adapters + integration)

Adds three reference adapters implementing the frozen conformance standard, and
the stage 3.5 integration checks. No five-gate, ERC judgment, signature, or MCP
logic changed.

- **Three reference adapters** (`chat_audit_mcp.evidence_adapters`, main package;
  public `evidence_mcp` API only): `ChatExportAdapter` (thin mapping of existing
  scan/query facts, no parsing rewritten), `EventJsonlAdapter` (synthetic
  structured log), `EmailCsvAdapter` (synthetic CSV email export). All three
  pass `check_adapter_contract()` and `run_standard_suite()`. Source-specific
  tests cover EOF, parse errors, confirmed cap, and boundary-not-covering-scope.
- **Determinism/replay properties** made executable
  (`packages/evidence-mcp/tests/test_determinism.py`): canonical digests ignore
  evidence/field order, same input rebuilds the same receipt, version changes
  alter the execution fingerprint only, verify stays separate from replay.
  Existing three-digest receipt and controlled replay are unchanged.
- **Stage 3.5 checks:** dependency direction verified (evidence-mcp zero reverse
  dependency; main declares subpackage), wheel builds with 11 modules and no
  chat-audit-mcp code, clean-target install runs the public suite 32/32 PASS
  with zero chat-audit import.
- **Docs:** new test record `stage3-adapters-and-integration-0.1.0.md` +
  index entry.
- **Tests:** subpackage 156 → 163 passed (+55 subtests); main 358 → 372 passed
  (+71 subtests), no regression. Python 3.15.

## Unreleased — 2026-12-11 (stage 3.3 conformance standard)

Adds a public, dependency-free conformance suite — the acceptance standard a
third-party adapter is measured against. No parser, verdict, signature, or MCP
logic changed.

- **New public module** `evidence_mcp.conformance` (exported at package root).
  A library, not a pytest module: callers own the test runner. Zero runtime
  dependencies, deterministic, no chat-audit-mcp import.
- **Two-track split.** Gate verdicts (`bundle.assess()`) are kept separate from
  coverage semantics (`adapt_completeness()` `can_verify` + bundle construction
  guard). `bundle.assess()` has no `verified_range` / terminal-status inputs, so
  the suite checks those on their real ERC path and never treats structural
  validation as semantic proof.
- **11-scenario matrix** (`G01`–`G11`) mapped onto the enforcing path, plus
  coverage checks `C01`–`C04` (empty basis refs, range outside query, unknown
  pagination, parse errors) and terminal FAILED / DENIED cases.
- **Metamorphic rules** encode the three hard promises: unknown never coerced
  to `False`/`0`, less evidence never strengthens, irrelevant descriptive
  bounds never worsen the verdict.
- **`check_adapter_contract()`** validates a third-party adapter (protocol
  shape, return type, serialization round-trip, unknown preservation, valid
  assessment); negative tests prove a broken adapter fails.
- **Docs:** `packages/evidence-mcp/docs/conformance.md` freezes PASS / FAIL /
  INDETERMINATE boundaries and the two-track rationale.
- **Tests:** new `test_conformance.py` (26 tests). Sub-package 130 → 156 passed
  (+55 subtests); main package 358 passed, no regression. Python 3.15.

## Unreleased — 2026-12-11 (stage 3.2 portable contract)

Adds the source-neutral adapter contract to `evidence_mcp`. No MCP tool,
parser, verdict, or signature logic changed; the five-gate decision and ERC
judgment are untouched and reused.

- **New public types** (`evidence_mcp`): `EvidenceRequest`, `EvidenceBundle`,
  `EvidenceAdapter` (a `runtime_checkable` Protocol) and
  `ContractValidationError`. Adapters need no import from `chat_audit_mcp` and
  no subclassing. Zero runtime dependencies.
- **Gate facts are source-neutral.** The bundle carries `results_exhausted`
  and `cap_has_more` (tri-state) rather than chat-specific `matched_count` /
  `page_end`; a streaming adapter can set them from EOF without inventing a
  match count. Unknown stays `None`, never coerced to `False` or `0`.
- **Coverage proof rule enforced at construction.** `scope_coverage_proven=True`
  requires non-empty `basis_refs`; declared/observed bounds alone are
  descriptive detail and cannot prove absence of internal gaps. This matches
  `adapt_completeness()`'s existing checkable-input rule.
- **Explicit serialization and schema.** `to_dict`/`from_dict` normalize
  timestamps to UTC `Z` with half-open `[start, end)`; new
  `evidence-bundle.schema.json` distinguishes required / nullable / optional
  fields. Public guide: `docs/contract.md`.
- **Audit doc:** `docs/stage3-field-mapping.md` (4 domains / 5 gates / 11
  atomic fields), with the two pre-freeze corrections applied.

**Acceptance:** 130 passed in the subpackage suite (28 new contract tests);
358 passed in the root suite. A third-party adapter can be built with only
`evidence_mcp` public imports, as covered by `tests/test_contract.py`.

## Unreleased — 2026-12-11 (protocolization, not a product release)

Packaging split only. No MCP tool, prompt, verdict, parser, or signature logic
changed. The goal is to make `evidence-mcp` independently publishable and
citable as a protocol package, not to grow the user-facing product.

- **Root wheel no longer vendors `evidence-mcp`.** `pyproject.toml` now builds
  only `src/chat_audit_mcp` and declares `evidence-mcp>=0.1.0` as a runtime
  dependency. `server.py`'s import is unchanged.
- **`evidence-mcp` is now a self-contained release unit.** Version is dynamic
  from `evidence_mcp/__init__.py` (`__version__ = "0.1.0"`); `project.urls` and
  a `dev` extra were added. The static `erc.schema.json` `$id` moved from the
  `chat-audit-mcp` namespace to `urn:evidence-mcp:erc:0.1.0` — done before
  first publication, because changing it afterward would be a breaking change.
- **Tests and protocol docs moved into the subpackage.** All 11 evidence/ERC
  test files now live under `packages/evidence-mcp/tests/`; the cross-package
  integration test `test_erc_real_data_slice.py` stays in the root `tests/`
  as designed. Both schemas and `evidence-mcp-protocol.md` moved to
  `packages/evidence-mcp/docs/`; README links were updated in both languages.
- **CI split.** Added `evidence-mcp-tests.yml` and `evidence-mcp-publish.yml`
  (tag `evidence-mcp-v*`). Root `tests.yml` and `publish.yml` install the
  subpackage from the checkout first, since `pip install -e .` cannot resolve
  the new dependency from PyPI before the subpackage is published.
- **Maintenance-mode notice added** to the README status line in Chinese and
  English: solo project, experimental, bug fixes only, no feature or SLA
  promise. No capability was removed; this makes the support boundary explicit.

**Publication order matters:** register `evidence-mcp` on PyPI (Trusted
Publishing, workflow `evidence-mcp-publish.yml`), confirm the name is
available, tag `evidence-mcp-v0.1.0`, then tag the root package. Until the
subpackage is live, `pip install chat-audit-mcp` from PyPI will fail to
resolve the new dependency — install both from a checkout instead.

**Tests:** 99 passed in the subpackage suite; 358 passed in the root suite;
subpackage wheel built cleanly (`evidence_mcp-0.1.0`, no main-package code).
See [docs/test-records/evidence-mcp-standalone-decoupling-0.4.2.md](docs/test-records/evidence-mcp-standalone-decoupling-0.4.2.md).

## 0.4.1 — 2026-12-07

Adds a configurable pre-parse size limit for whole-document JSON exports to
reject over-limit inputs before parsing. The default is 128 MiB
and can be overridden with `CHAT_MAX_SOURCE_FILE_BYTES`. The limit applies to
Telegram Desktop JSON and QQ whole-document JSON, but not QQ JSONL/NDJSON,
which remains on its streaming/indexed path. Oversized files return
`SOURCE_FILE_TOO_LARGE` from message queries and a clear discovery warning.
The limit bounds input size; it does not guarantee every under-limit file fits
in memory on every machine.

## 0.4.0 — 2026-12-07

Adds the Evidence Requirement Contract (ERC) P0 — a new, deterministic,
dependency-free judgment engine and public API surface under
`evidence_mcp.erc`. This is a feature addition (new modules and types), not a
bug fix, so it takes the minor version rather than a patch.

**New public API** (`evidence_mcp.erc`, six modules): `models` (strict frozen
dataclasses + Enums: `EvidenceRequirement`, `EvidenceDeclaration`,
`EvidenceObject`, `Obligation`, `JudgmentReceipt`, `Match`, `Claim`, `Gap`,
`ReasonCode`, ...), `propositions` (`EXISTS` / `ABSENT` obligation compiler),
`evidence` (witness screening), `judge` (obligation evaluation + overall
derivation), `adapter` (conservative five-gate completeness adapter), and
`receipt` (three-digest receipts + controlled replay). Exported via
`evidence_mcp.erc.__all__`; the parent `evidence_mcp` package re-exports `erc`.

**Behavioral guarantees locked by tests:**

- `EXISTS` and `ABSENT` are not symmetric: the same declaration plus the same
  evidence satisfies an `EXISTS` proposition but leaves `ABSENT`
  `indeterminate` when coverage is unproven.
- Unknown stays unknown: `pagination_exhausted=None` and `parse_errors=None`
  are preserved as `None`; only `pagination_exhausted is True` with
  `parse_errors` an actual `int == 0` can reach `verified`. No unknown is
  silently upgraded to verified.
- Match checks field **and** value on both the evidence match and claim
  (`_matches`); a value match on the wrong field is rejected.
- Evidence with `span.end > len(quote)` is downgraded to invalid (not counted
  as witness or candidate, no exception). Non-VERIFIED evidence carrying
  `verified_range` is rejected as illegal input.
- Receipts carry three separate digests (`input_digest`,
  `execution_fingerprint`, `receipt_digest`). `verify_receipt()` additionally
  re-derives `overall` from obligations and fails `OVERALL_MISMATCH` on
  contradiction. `verify_receipt()` and `replay_judgment()` are distinct APIs
  with distinct check/reason codes — verifying a receipt is not replaying the
  judgment. Tampered snapshots fail closed as `not_replayable`.
- A runnable vertical slice (`packages/evidence-mcp/examples/erc_vertical_slice.py`,
  exit 0) and 4 end-to-end acceptance tests lock §5 semantics across both
  branches, including verify/replay agreement and unknown-input preservation.

**Scope boundary:** ERC P0 does **not** modify the MCP server surface. No new
tool, no new prompt, and no change to `trust_gate` / `resolve_decision`
verdicts or the parameterized gate. Receipts prove protocol-internal
consistency and replayability; they do not prove source authenticity, data
integrity, or that a human approved anything.

**Tests:** 390 passed (295 released baseline + 58 ERC first half + 24 ERC
second half + 9 second-review fixes + 4 vertical slice). CI run #74 on commit
`3d903d5` was green on Python 3.11 / 3.12 / 3.13 before this bump.

## 0.3.2 — 2026-12-06

Test-only release. No runtime code, tool schema, verdict, or signature logic
changed. It exists so that the bilingual safety property is enforced by a
regression test **in the published package**, not just in an unstaged local
file (the test landed after the `v0.3.1` tag).

- Adds `CliTests::test_bilingual_lines_cannot_silently_disappear` to
  `tests/test_out_of_band_approval.py`. It asserts English lines on every
  user-facing CLI surface: keygen hints, the confirmation screen (including
  `reading aid only — not signed`), the deny path, and error output.
  A Chinese-only screen would make a non-Chinese signer blind-sign — the exact
  failure the out-of-band design exists to prevent.
- The test was verified in reverse: temporarily removing one English line made
  it fail with the exact missing string, and the file was restored with no
  residual diff. Passing proves the current state; failing on deletion proves
  the guard is real.
- 295 tests pass (294 + 1). Documentation version markers follow the bump.

## 0.3.1 — 2026-12-06

Display-layer only: the human-side `chat-audit-keygen` and `chat-audit-confirm`
CLIs now print every prompt and every line of the confirmation screen in both
Chinese and English. The Chinese lines are kept verbatim; English lines are
added alongside. No tool, verdict, signature, or test behavior changed.

This is a safety fix, not a cosmetic one. Out-of-band confirmation is built on
"never blind-sign a hash": the human must be able to read the screen they are
approving. A non-Chinese speaker who could not read the Chinese-only screen
would have been reduced to typing `approve` without understanding it — the
exact blind-signing the design exists to prevent.

- Confirmation screen labels are bilingual (`操作 / Operation`,
  `目标 / Target`, `当前判定 / Verdict`, ...). All values still come from the
  same stored fields.
- The Chinese summary remains the signed text. The English summary is added
  as a **reading aid only — not signed**, explicitly labelled as such, so a
  translation is never mistaken for the bytes covered by the signature.
- Prompts, errors, progress and hints (keygen, passphrase, expiry, tamper
  warnings, proof handoff) are bilingual. Error codes stay ASCII.
- `stdout` still carries the proof JSON only, so `> proof.json` keeps working.
  Verification logic (three checks, nonce, fail-closed) is untouched.
- 294 tests still pass; the three Chinese strings asserted by the CLI tests
  are preserved verbatim.

## 0.3.0 — 2026-12-06

Adds the third reviewer capability: a multi-source repository profile that
collects objective facts from allowlisted external sources and folds them into
readable, fact-cited inferences. The gate stays default-deny.

- **New MCP tool `profile_repository`** (`repo`, optional `package`,
  `allow_network=false`). It is a fifth tool; `trust_gate`'s contract and error
  codes are untouched. `allow_network=true` is a call-scoped grant, revoked on
  exit — the same consent semantics as `trust_gate`.
- **New `chat_audit_mcp.profile` package.** `evidence.py` defines the fact /
  inference model with an enforced boundary: every non-`insufficient_evidence`
  inference must cite at least one fact key whose `fetch_status` is `ok`.
  Bare conclusions are not representable (`validate_inferences` rejects them).
- **Two fetchers**, both through the `OutboundRequest` intent abstraction:
  GitHub (`repo_metadata` + `commit_count`) and OSV (`cve_list`). Both wrap
  responses as untrusted data, keep only bounded scalars/IDs (never advisory
  prose or commit messages), and convert every source failure to a
  `fetch_status` (`ok`/`rate_limited`/`denied`/`failed`/`no_data`/`skipped`)
  instead of throwing through the tool.
- **Two new allowlisted endpoints**: `github.commits` (GET,
  `api.github.com`) and the existing `osv.query` reused. `github_commits`
  becomes a new allowed action. No new netloc, no API key.
- **Readable fusion table** (`fusion.py`): public thresholds, every inference
  cites its facts, and a failing source yields posture `warn` plus an
  `insufficient_evidence` note — never a hard block and never a bare verdict.
- **Tool-schema and handshake updated** to advertise five tools. 17 new tests
  in `tests/test_multi_source_profile.py`.

Honest boundary: this profiler reports cited, bounded evidence — it does not
prove a repository is safe. `SourceFetchStatus` here describes one outbound
request's health and is deliberately distinct from `evidence_mcp.FetchStatus`,
which grades local export completeness.

## 0.2.1 — 2026-12-05 (not published to PyPI)

Superseded by 0.3.0, which carries the same metadata fix together with the
reviewer line A changes. The 0.2.0 artifacts on PyPI are immutable.

### PyPI README metadata

The 0.2.0 package on PyPI was published without a `readme` declared in
`pyproject.toml`, so its project page rendered only a few hundred bytes of
plain-text description instead of the full documentation.

- `pyproject.toml` now declares `readme = "README.md"`. The built package
  metadata grows from a few hundred bytes to ~54 KB, and the PyPI project
  page shows the complete README (English + 中文).
- **Metadata-only release.** No code, contract, tool behavior, or test
  changed. The version is bumped only so PyPI accepts a fresh upload — the
  0.2.0 artifacts cannot be overwritten.

## 0.2.0 — 2026-12-04

### Out-of-band approval (Ed25519)

The gate can now verify that a human signed the exact decision it is about to
execute, instead of only proving that the approval sequence was followed.

- **New `chat-audit-keygen` / `chat-audit-confirm`.** The private key lives on
  the human side, passphrase-encrypted (PKCS8, mode 600); the gate is given only
  a public key via `CHAT_AUDIT_APPROVAL_PUBKEY`. The confirm CLI renders the
  operation, target, verdict, every risk item and the summary, then signs that
  same payload — it never asks a human to sign an opaque hash. Human-readable
  output goes to stderr; stdout carries the proof JSON only.
- **Three checks, not one.** Signature, hash binding to the stored decision
  (`params_hash` / `verdict_hash` / `decision_id` / `nonce`), and readable
  summary equality. A valid proof lifted onto a different decision, or a
  re-signed payload whose prose contradicts its numbers, is refused with
  `PROOF_MISMATCH`; the decision stays pending.
- **Fail-closed when a key is configured.** Missing proof → `PROOF_REQUIRED`;
  an unreadable or wrong key → `PROOF_INVALID`. It never silently falls back to
  `agent_callable_tool`.
- **Proof nonces enter `_used_nonces`.** Ed25519 is deterministic, so replay
  defence cannot rely on "the signature looks different".
- **New invariant I11**, contract §12.5 (how to enable it, what it does and does
  not prove), six new error codes, and `cryptography>=42` as a runtime
  dependency. That wheel was already pulled in transitively by `mcp`
  (`mcp/server/request_state.py` imports it), so declaring it directly makes an
  existing requirement explicit and pins a floor rather than adding a new
  install burden. `consent_verifiable_by_gate` becomes true only with
  `consent_verification_scope="key_holder_signature"` — a key holder, never a
  verified person.
- **Audit trail** records `approval_method` and a 16-hex `proof_fingerprint`,
  never the proof itself.
- **24 new tests** (`tests/test_out_of_band_approval.py`), including the
  readable-field/hash mismatch case.

### Outbound intent layer (egress extension)

- The egress allowlist gains a two-field intent abstraction —
  `OutboundRequest(action, target)` — so callers state *what* they want (`repo`,
  `package`) rather than passing raw URLs. Two new allowlisted templates:
  `github.repo` (GET repo metadata) and `osv.query` (POST package vulnerability
  lookup; values travel in a JSON body, never the URL). `build_outbound_request`
  validates the action against a whitelist and the target against format regexes
  (`owner/repo`, `ecosystem:name[:version]` with an explicit ecosystem whitelist
  and length/charset bounds on name and version); `resolve_outbound` /
  `execute_outbound` then fetch. Non-GET redirects are refused outright (301/302
  drop the body, 307/308 keep it), so a POST can never silently lose its
  payload.

### Fixed: `allow_network` was process-scoped, not call-scoped

- `allow_network=true` used to open the process-wide network gate, so "consent
  once" silently meant "consent for the whole process". It is now a call-scoped
  grant revoked when the call ends (contract §5.4, invariant I10), with a
  `gate-scope` test record covering the regression.

### Directory readiness

Directory-readiness pass. Everything here makes the published snapshot describe
the real code; no new verdict behaviour.

- **Corrected claim: "zero network requests" was no longer true.** The MCP
  instructions and module constant said the package makes no outbound calls,
  but `trust_gate` has had an opt-in outbound path since 0.1.6. Split into
  `CHAT_PARSING_NETWORK_REQUESTS = 0` (the parsing path, still enforced by the
  audit-hook test) plus `TRUST_GATE_OUTBOUND_POLICY` (opt-in, call-scoped,
  allowlisted). README (zh + en), PRIVACY.md and both tool descriptions now say
  which path is which.
- **Soft start: configuration errors moved from import time to call time.**
  A half-set `SOURCE_COVERAGE_*`, an unsupported `CHAT_PARSER`, an invalid
  `CHAT_SOURCE_TIMEZONE`, or a `CHAT_FILE_NAME` escaping `CHAT_IMPORT_ROOT`
  used to raise during import, so an MCP host (or a directory validator) could
  never reach `initialize` / `tools/list`. The same misconfiguration now
  surfaces as `discovery.status="unconfigured"` or `SOURCE_UNCONFIGURED`.
  Fail-closed is unchanged: no source file is opened on that path.
- **Annotations confirm the outbound side effect.** `trust_gate` keeps
  `read_only=false`, `idempotent=false`, `open_world=true`, and its description
  now names `allow_network` and the outbound condition; `resolve_decision`
  stays `open_world=false` because it only changes process-local state. Neither
  is marked read-only to look better in a review.
- **Added `PRIVACY.md`** (required by the Claude and OpenAI directories):
  data processed, where it stays, the one opt-in outbound path, the metadata
  that cannot be hidden, retention, credentials, and user controls.
- **Added `[project.urls]`** so directory checks can cross-reference the
  project, and fixed the README version (said 0.1.4, actually 0.1.7).
- **Fixed the shipped tool contract.** `docs/tool-schemas.json` declared only
  the two parsing tools while README pointed at it as the complete contract — a
  stale document that says "2 tools" no matter which commit is read. It now
  declares all four tools, plus the new `SOURCE_UNCONFIGURED` /
  `source_unconfigured` / `discovery.status="unconfigured"` values.
- **Handshake tests.** `tests/test_stdio_handshake.py` spawns the real entry
  point and speaks raw JSON-RPC over stdio, so "a host can start this server and
  list its tools" is a verified claim rather than a manual check.

## 0.1.7 — 2026-12-03

Fixes five review findings, four of them behaviour and one of them an
over-claim. The over-claim is the important one.

- **Corrected claim: the degraded path cannot constrain the Agent.**
  `resolve_decision` is an MCP tool and only an Agent can call an MCP tool, so
  the Agent can approve its own block. The token enforces sequence and
  auditability, not human authorship. `consent_provenance:
  "mcp:resolve_decision"` was replaced by honest values —
  `agent_callable_tool` / `host_elicitation_handler` — plus a constant
  `consent_verifiable_by_gate: false` and a `consent_note` on approval. Contract,
  README and both MCP tool descriptions say this out loud.
- **Fixed: resume replaced the approved verdict.** Resume re-queried the source
  and returned a fresh verdict, so a source that improved from F to A after
  approval would come back `pass` with `human_approved=true`. The decision now
  stores `verdict_obj` and resume replays it (`verdict_source:
  "decision_snapshot"`) with no second outbound request; a missing snapshot
  fails closed.
- **Fixed: silent fallback into the soft path.** `ELICITATION_UNSUPPORTED` was
  defined but never emitted. Both fallback reasons are now audited as
  `elicitation_degraded` (`handler_not_injected` / `mode_off`).
- **Fixed: caller error reported as human denial.** An unknown decision action
  raised `HUMAN_DENIED`; it now raises `INVALID_DECISION_ACTION`.
- **Fixed: `params` could shadow the real target.** Reserved keys (`target`,
  `operation`) are rejected with `PARAMS_RESERVED_KEY` before any outbound call,
  so the displayed source can no longer diverge from the hashed one.
- New contract invariants **I8** (replay the approved verdict) and **I9** (never
  claim a verified human). 14 new tests; trust-gate suite 47, full suite
  **176 passed**, no regressions.

## 0.1.6 — 2026-12-03

- Move the trust verdict onto the MCP surface as a gate that is also the only
  outbound proxy: `trust_gate` evaluates and forwards, `resolve_decision` is
  the only path that issues a `decision_token`. A `block` result returns
  `status="awaiting_human"` with `decision_token=null` and does not hand back
  the payload that triggered it.
- `decision_token` is HMAC-signed over `(decision_id, operation, params_hash)`,
  single-use, TTL-limited and fail-closed on every anomaly (missing, expired,
  bad signature, param mismatch, replay, unknown decision).
- Two execution modes with honest labels: an injected elicitation handler keeps
  the human brief out of LLM text generation (`verbatim_present=true`); the
  degraded relay marks itself `verbatim_present=false` with a disclaimer and
  never pretends to be a hard guarantee.
- Non-pass results carry `trust_label.require_warning_prefix=true`, and
  `summarize_chat_range` now enforces that prefix. `CHAT_AUDIT_TRUST_WARN=block`
  optionally escalates warn to a human stop; the default stays "warn passes".
- The API key stays inside the gate process: it appears in no result, no audit
  line and no error message; audit records a token fingerprint only.
- 33 new honesty negative-regression tests mapped to contract invariants
  I1–I7; full suite **162 passed**, no regressions. Two real bugs were caught
  and fixed in the process: the verdict was computed over the untrusted
  envelope instead of its payload (every verdict silently became `block`), and
  the elicitation branch called an unimplemented `_approve()`.
- Add `docs/trust-gate-contract.md` and a test-record index with raw runner
  output.

## 0.1.5 — 2026-12-03

- Add `chat-audit-trust`, a trust gate that queries the M8ven Tool Trust API
  and returns a project-defined pass/warn/block recommendation with
  grep-style exit codes (0/1/2; 3 = unable to evaluate).
- Every outbound request goes through a five-piece network barrier: a
  default-deny network gate (explicit `--allow-network` consent), an egress
  allowlist of hard-coded endpoint templates with per-hop redirect checks,
  pre-flight rate limiting plus circuit breaking, structured untrusted-data
  markers on every parsed response, and a one-line JSON audit log on stderr
  that never records API keys.
- The MCP tools remain fully offline; the barrier lives in the CLI extension
  only, and the CLI defaults to sending nothing without explicit consent.
- 71 new tests (71 passed) covering the barrier and the verdict rules; full
  suite 128 passed, no regressions.

## 0.1.4 — 2026-12-03

- Add `chat-audit-report`, a standalone CLI that parses a local export and
  renders a self-contained, print-friendly HTML audit report (completeness
  verdict, six-gate breakdown, source-file SHA-256 with independent
  verification commands, `network = 0` processing declaration).
- The CLI is a rendering layer over the same query/parsing/completeness logic
  the MCP tools use; it never recomputes a completeness verdict.

## 0.1.3 — 2026-12-02

- Replace the in-memory SQLite offset index with a pure-Python byte-offset
  index: a frozen `OffsetIndex` dataclass of sorted `(timestamp_us, record)`
  tuples queried with `bisect_left`. A static directory scan misread
  `sqlite3.connect(":memory:")` plus `CREATE TABLE`/`INSERT` as a write side
  effect and flagged the read-only hint; the fix removes the write call instead
  of weakening the annotation, so the read-only claim becomes actually true.
  Cost: the SQL composite index is gone, but queries stay O(log n) via bisect.
  M8ven has confirmed that this change traces directly to our false-positive
  report (`docs/m8ven-false-positive-report.md`), and that the report is the
  authoritative record of why the change exists; it was adopted by the platform.

## 0.1.2 — 2026-12-02

- Declare all four MCP tool-annotation hints on both tools: read-only,
  non-destructive, idempotent, and open-world.
- Add name-based tool discovery tests covering both registered tools.

## 0.1.1 — 2026-11-30

- Validate parser declarations while building the registry; invalid streaming or
  byte-offset capabilities now fail during import/registration.
- Use one computed page boundary for SQLite offset-index selection and response
  paging.
- Clarify that `records_scanned_this_call` on a cache miss describes the full
  index-building scan, while `indexed_records_read_this_call` describes page
  rereads.
- Include QQ JSONL/NDJSON streaming and metadata-only byte-offset indexing, the
  adapter conformance suite, and its synthetic benchmark.
