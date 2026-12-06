# Test record — 0.3.0 independence & fault-injection check

- Date: 2026-12-06
- Environment: Python 3.15 (global), unittest, Windows
- Command:
  `python C:\Users\35742\Desktop\independence_test.py`
- Result: **19 passed** (0.004s)
- Scope: three-layer isolation + 5-scenario fault-injection matrix, run
  standalone from a desktop file (not part of `tests/`), zero real network.

## Coverage matrix

| Scenario | Tests | What it locks in |
| --- | --- | --- |
| L2 import isolation | 2 | the five `network/` modules + `m8ven` import independently (no hard coupling) |
| S1 gate closed (default-deny) | 5 | gate starts closed; `assert_gate_open` raises `NETWORK_GATE_CLOSED`; guard reports `gate_closed`; direct `fetch_url` is blocked before any socket; opening the gate flips guard to `ok` |
| S2 egress allowlist | 5 | unknown endpoint key / unknown param / missing required param → `EGRESS_BLOCKED`; param values URL-encoded (cannot smuggle extra query fields); POST endpoint cannot go through `fetch_url` (GET-only) |
| S3 rate limit | 1 | second request inside the window → `rate_limited` with positive `retry_after_seconds` |
| S4 circuit breaker | 2 | open after N failures → `circuit_open`; cooldown → `half_open` probe → success closes |
| S5 bypass attempt | 2 | a closed gate never consumes rate quota; `call_scoped_grant` restores the closed state on exit |
| cross-layer isolation | 2 | a closed gate does not break `untrusted`/`audit` (they never network); rate-limiter state is independent of gate open/close |

## Notes

- Zero real network traffic: every blocked path is asserted on local state
  only; the one `fetch_url` call is against a closed gate and raises before
  any socket work.
- This check is deliberately **standalone** — the script lives on the desktop
  and is not committed under `tests/`, because its purpose is to verify the
  barrier in isolation, not to extend the regression suite.
- Remaining human verification (not reproducible in-process): run
  `chat-audit-trust` with the gate closed and confirm it returns instantly
  with exit code 3 and a `gate_closed` audit line; then rerun with
  `--allow-network` and confirm a real request plus a one-line JSON audit
  record carrying `http_status` and `consent_by`.
