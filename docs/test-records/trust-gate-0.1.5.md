# Test record — 0.1.5 network barrier + trust gate

- Date: 2026-12-03
- Environment: Python 3.15 (global), pytest 9.2.0, Windows
- Command:
  `python -m pytest tests/test_network_gate.py tests/test_egress_allowlist.py tests/test_policy.py tests/test_audit.py tests/test_untrusted.py tests/test_trust_check.py -v`
- Result: **71 passed, 7 subtests passed** (0.18s)
- Full-suite regression: **128 passed, 24 subtests passed** (7.00s) — no regressions.

## Coverage matrix

| Suite | Tests | What it locks in |
| --- | --- | --- |
| test_network_gate | 8 | default-deny; consent provenance (`cli:--allow-network` vs env); structured `NETWORK_GATE_CLOSED` error text; truthy env variants; explicit consent wins over env |
| test_egress_allowlist | 12 | template-only URL building; unknown params / missing params blocked; URL-encoded values cannot smuggle extra query fields; hard-coded allowlist is https + m8ven.ai only; redirect guard blocks cross-host, non-https and excessive hops; closed gate blocks fetch before any network call |
| test_policy | 12 | fixed-window limiting with retry-after; sliding window; per-day window; breaker open after N failures; success resets count; half-open probe: success closes, failure reopens immediately; guard ordering gate → rate → breaker |
| test_audit | 8 | one JSON line per event; event schema has no headers/key fields; serialized output never contains secret text; URL redaction strips query; logging failures are silent; UTC timestamps |
| test_untrusted | 4 | provenance + fixed anti-instruction note; frozen dataclass; scalar/list payloads |
| test_trust_check | 27 | verdict rules at every boundary (fail items, grade D/F, low score, yellow→warn, configurable thresholds); exit codes 0/1/2/3; barrier order (closed gate blocks with zero network calls, 429/network errors trip the breaker, 404/401 do not); audit log never contains the API key; JSON output carries rule-source honesty |

## Notes

- No real network traffic in any test: the M8ven client runs against a mocked
  egress transport and the CLI against a mocked client. The closed-gate test
  asserts `fetch_url` is never called.
- One real bug was found and fixed during this run: `to_verdict` returned an
  empty findings dict for non-dict payloads and the text renderer raised
  `KeyError` (surfaced by `test_closed_gate_exit_code_3`). The renderer now
  reads findings with `.get(key, 0)`, and non-dict payloads get a zeroed
  findings dict.
- A second test-design bug was fixed: the original closed-gate CLI test
  mocked the M8ven client, which bypassed the gate entirely — it never
  exercised what it claimed. It now runs the real client and asserts that
  no network call happens while the gate is closed.
