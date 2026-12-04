# Step 0 + Step 1: contract honesty boundary + egress intent-abstraction layer

| Field | Value |
| --- | --- |
| Date | 2026-12-03 |
| Version | 0.1.7 (unchanged — bump pending owner) |
| Theme | Contract §12 "proof boundary" + B foundation: GitHub/OSV egress templates + `OutboundRequest` intent-abstraction layer |
| Result | **212 passed** in 2.528s |
| Environment | Python 3.13.14 (WorkBuddy-bundled `C:\Users\35742\.workbuddy\binaries\python\versions\3.13.12\python.exe`) |
| Raw output | [raw/0.1.7-egress-intent-unittest.txt](raw/0.1.7-egress-intent-unittest.txt) |

## What changed

### Step 0 — contract honesty boundary (`docs/trust-gate-contract.md`)
Added §12 "Proof boundary (honest statement)", landing the conclusion of
[`docs/ideal-alignment-assessment.md`](../ideal-alignment-assessment.md) §4
into the contract:

- §12.1 a table of "what the tech can prove / cannot prove" for both privacy
  and consent, identical in wording to the assessment doc §4.
- §12.2 forward-looking clause: when out-of-band signature lands and
  `consent_verifiable_by_gate` flips to `true`, it **must** carry
  `consent_verification_scope: "key_holder_signature"` + `consent_note`.
  Strings implying "verified real-person free will" are forbidden.
- §12.3 the five nails (no blind-signing hashes, three-way verification,
  nonce into `_used_nonces`, fail-closed once a pubkey is configured,
  passphrase as a precondition not a deployment tip).
- §12.4 the cost of absolute proof: only "no network + offline manual
  approval" approaches it, at the cost of giving up networking.

### Step 1a — egress endpoint templates (`network/egress.py`)
- `EndpointTemplate` gained a `method` field (default `"GET"`, backward
  compatible).
- Two new templates: `github.repo` (GET, `owner`/`repo` params, anonymous
  API within its 60/hour limit) and `osv.query` (POST, fixed URL,
  `ecosystem`/`name`/`version` params — values travel in a JSON body, never
  the URL).
- `build_url` now returns the fixed URL for POST endpoints after validating
  parameter *names*; `fetch_url` rejects POST endpoints (they must go
  through the outbound request layer) so a GET-only caller cannot fire a
  POST by mistake.
- Source-selection rationale (NVD anonymous largely 403 since 2024 → OSV.dev;
  key-bearing endpoints deferred to avoid reintroducing a credential surface)
  is documented inline and in the assessment doc.

### Step 1b — intent-abstraction layer (`network/egress.py`)
- `OutboundRequest(action, target)` — a frozen dataclass with **only two
  fields**. There is deliberately no field for chat content, message text,
  speaker names, or timestamps, so the request-construction input set cannot
  carry raw chat data even if a caller tried.
- `build_outbound_request(action, target)`: action must be in `ALLOWED_ACTIONS`;
  target must match the format dictated by the action's target kind
  (`repo` → `owner/repo` regex; `package` → `ecosystem:name[:version]` with
  ecosystem whitelisted). Anything else raises `EGRESS_BLOCKED` before any
  request exists.
- `resolve_outbound` decomposes a target into endpoint params; `execute_outbound`
  dispatches GET through `fetch_url` and POST through a JSON-body builder +
  guarded opener (redirect hops re-checked against the allowlist, just like GET).

## Coverage matrix

| Concern | Test | Class |
| --- | --- | --- |
| `OutboundRequest` has only `action`/`target`, no chat-content field | `test_fields_are_exactly_action_and_target`, `test_no_chat_content_field_exists` | `OutboundRequestStructureTests` |
| Whitelisted actions only | `test_action_not_in_whitelist_rejected` | `BuildOutboundRequestTests` |
| Repo target format (`owner/repo`) | `test_repo_target_missing_slash_rejected`, `..._with_spaces_rejected`, `..._extra_slash_rejected`, `..._smuggling_into_package_action_rejected` | `BuildOutboundRequestTests` |
| Package target format (`ecosystem:name[:version]`) | `test_package_target_missing_colon_rejected`, `..._unknown_ecosystem_rejected`, `..._empty_name_rejected`, `..._empty_version_rejected`, `..._smuggling_into_repo_action_rejected` | `BuildOutboundRequestTests` |
| Target decomposition | `test_repo_resolves_to_owner_repo_params`, `test_package_with_version_resolves`, `test_package_without_version_omits_version_key` | `ResolveOutboundTests` |
| POST body shape (OSV) | `test_osv_body_has_package_and_version`, `test_osv_body_without_version`, `test_unknown_post_endpoint_has_no_body_builder` | `PostBodyTests` |
| Gate precedence (GET + POST) | `test_execute_get_blocked_by_closed_gate`, `test_execute_post_blocked_by_closed_gate` | `ExecuteOutboundGateOrderTests` |
| GET dispatch + POST body/url/method (mock, no network) | `test_get_dispatches_to_fetch_url_with_resolved_params`, `test_post_sends_correct_body_url_and_method` | `ExecuteOutboundDispatchTests` |
| Egress allowlist all-https, three hosts | `test_allowlist_is_hardcoded_https_only` | `BuildUrlTests` (egress) |
| GitHub substitution + path-segment smuggling blocked | `test_github_repo_endpoint_substitutes_owner_and_repo`, `test_github_repo_owner_cannot_smuggle_path_segments` | `BuildUrlTests` (egress) |
| OSV fixed URL + param-name validation | `test_osv_query_returns_fixed_url_and_validates_param_names`, `test_osv_query_rejects_unknown_param` | `BuildUrlTests` (egress) |
| `fetch_url` rejects POST endpoints | `test_fetch_rejects_post_endpoint` | `FetchUrlGateOrderTests` (egress) |

## What this run does and does not prove

- **Proves**: the `OutboundRequest` type structurally cannot carry chat
  content (field-set assertion); format constraints reject malformed targets
  before any request exists; the gate precedes every outbound path (GET and
  POST); POST bodies are assembled from validated params into the OSV shape;
  the allowlist is hard-coded https across three hosts.
- **Does not prove**: real network behavior — the dispatch tests mock the
  opener / `fetch_url`; an integration test against live GitHub/OSV is
  intentionally out of scope here (it would need the gate open and real
  network egress). It also does not prove "the target was authorized by a
  human" — that is the authorization-source boundary called out in the
  assessment doc §1 and contract §12.1, and is exactly what step C (out-of-band
  confirmation) is meant to address.
- **No regression**: the prior 181-passed baseline (gate scope + version
  single-sourcing) still holds; the 31 new tests are additive.

## Reproduce

```bash
cd C:\Users\35742\Documents\Codex\2026-11-28\new-chat\outputs\chat-audit-mcp
C:\Users\35742\.workbuddy\binaries\python\versions\3.13.12\python.exe -m unittest discover tests
```
Expected: `Ran 212 tests ... OK`.

Focused on this step's new surface:

```bash
python -m unittest tests.test_egress_allowlist tests.test_outbound_request -v
```
Expected: 17 + 26 = 43 tests, all OK.
