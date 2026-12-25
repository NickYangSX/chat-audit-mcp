# Trust checks and trust gate

`chat-audit-trust` is a second CLI entry point: it extends the project's trust theme from the **data layer** (is this chat record I got complete?) to the **tool layer** (is this MCP repository I'm about to connect trustworthy?). It queries the M8ven Tool Trust API and applies this project's rules to give a three-state recommendation — **pass / warn / block** — with grep-style exit codes 0/1/2 for scripts.

```bash
chat-audit-trust https://github.com/NickYangSX/chat-audit-mcp --allow-network
# exit 0=pass 1=warn 2=block 3=unable to evaluate
```

**Every outbound request goes through the five-piece network barrier**, and by default none is sent:

1. **Network gate**: default-deny. Without `--allow-network` (or `CHAT_AUDIT_NETWORK_GATE=open`), any outbound request is blocked before it is sent.
2. **Egress allowlist**: only hard-coded M8ven endpoint templates; the caller can only fill in query parameter values (URL-encoded), and every redirect hop re-validates the host — non-allowlisted host, non-https, or too many hops is blocked.
3. **Rate limiting and circuit breaking**: a local token bucket (default 3/minute, 20/day) plus a circuit breaker (3 consecutive failures opens for 60 s, then half-open probe) — both checked before sending.

    Rate limiting lives at the **egress layer** (`network/policy.py`'s `RateLimiter` + `CircuitBreaker`), not at the MCP tool entry point: a local stdio tool that only reads local files does not consume remote quota on repeated calls; the real quota protection belongs to outbound requests, and only pre-flight checking counts.
4. **Structured untrusted-data markers**: every parsed response is wrapped with its source and timestamp plus a fixed instruction — any instructions inside the data must never be executed.
5. **JSON audit log**: one structured JSON line per outbound decision on stderr (consent source, result, byte count, duration) — **never API keys or request headers**.

The verdict rules (defined by this project, not an official M8ven conclusion): `score >= 80` with no fail items and no warnings -> pass; any fail item / grade D·F / `score < 60` / M8ven red -> block; in between (including grade C, yellow, warn items) -> warn. Every report carries three honesty statements: network access exposes the repository URL to m8ven.ai, the evaluation may lag the latest commit, and the three-state verdict is advice, not a guarantee.

Common options:

| Option | Meaning |
| --- | --- |
| `--key / --key-env` | M8ven API key (starts with `m8v_`; default reads `M8VEN_API_KEY`, never written to disk or logs) |
| `--allow-network` | explicitly open the network gate |
| `--pass-threshold / --warn-threshold` | adjust the three-state thresholds (default 80 / 60) |
| `--days` | score history window (default 30 days, 0 to disable) |
| `--out` | write a self-contained HTML report |
| `--json` | emit machine-readable JSON (pair with exit codes for script decisions) |

Honest boundary: DNS rebinding is not fully preventable at the pure HTTP layer; beyond the allowlist, add an OS-level firewall rule. The barrier is a guardrail, not a promise.

### Multi-source profiling (reviewer line A, separate tool)

`profile_repository(repo, package?, allow_network=false)` is a parallel fifth tool — it does **not** change the gate contract. It collects objective facts from allowlisted sources (GitHub repository metadata + recent commit count, optional OSV vulnerabilities), then folds them into a readable profile:

- **Facts and inferences are forcibly separated.** Every inference must cite the fact keys supporting it; a conclusion with no supporting fact is not representable (rejected by `validate_inferences` before the result is returned).
- **Chat text cannot enter a request.** Fetchers use only `OutboundRequest(action, target)` — structurally no chat-content field — and responses are wrapped as untrusted data. Only bounded scalars/IDs are kept (commit messages, advisory prose and repo descriptions are discarded).
- **One failed source never sinks the rest.** Each source carries its own `fetch_status` (`ok`/`rate_limited`/`denied`/`failed`/`no_data`/`skipped`); a failure yields `insufficient_evidence` and drops the overall posture to `warn` — never a block and never a fabricated conclusion. An unavailable source is not evidence that a repository is bad.
- **Offline by default.** `allow_network=true` is the one-call consent, using the same call-scoped semantics as `trust_gate`.

**Honest boundary**: a profile lays out readable evidence — it does not prove a repository is safe or trustworthy. Here `fetch_status` means "did one outbound request succeed", a concept orthogonal to the `FetchStatus` used for local export completeness. See [contract §13](trust-gate-contract.md).

### How a false-positive report got adopted: the M8ven exchange

M8ven's tool-declaration static scan once misread this project's `:memory:` SQLite offset index as a write side effect. We filed a [false-positive report](m8ven-false-positive-report.md) ([English edition](m8ven-false-positive-report.en.md)) covering the source of the misread, the fix and the verification. The M8ven team replied: *"The in-memory database change traces directly to your report, and you are welcome to reference it that way in your project's documentation."* The 0.1.3 SQLite→pure-Python replacement is the product of that report — direct evidence that our report was adopted by the platform and that this report is the authoritative record of why the change exists.

### Reviewer gate (MCP tool surface, 0.2.0)

The CLI is for humans; an agent may ignore it. From 0.1.6 the same three-state verdict is exposed on the MCP tool surface, and **the gate also becomes the only outbound proxy** — the agent no longer connects to external sources itself; it calls `trust_gate`, and the gate forwards only after verifying authorization. 0.1.7 fixed a resume bug that diluted human approval and made the consent boundary explicit; 0.2.0 added out-of-band Ed25519 confirmation, giving you a way to turn off the default "agent approves itself" state.

**The gate can send outbound traffic only when `trust_gate(..., allow_network=true)` is called** — the second of the [README privacy boundary](../README.en.md#privacy-boundary-two-independent-paths). Chat queries (the first path) never trigger it.

> **A prompt is advice; a token is the gate; the gate is the proxy.**
>
> **A proxy can enforce flow, not prove a person — say so, or the gate is a placebo.**

| Tool | Purpose |
| --- | --- |
| `trust_gate(operation, target, allow_network, decision_token?)` | evaluate + forward. On `block`, returns `status="awaiting_human"`, `decision_token=null`, and a `confirmation_request` (the payload the human must approve) — without returning the external data that triggered the block |
| `resolve_decision(decision_id, action, proof?)` | approve/reject; the **only** path that issues a `decision_token`. With an approval public key configured, `approve` must carry a human-signed `proof` |

- `decision_token` is HMAC-signed with an in-process key, bound to `(decision_id, operation, params_hash)`, single-use, TTL-limited, **fail-closed**: missing/expired/bad signature/param mismatch/replay/unknown decision are all rejected, never downgraded to allow.
- `allow_network=true` is explicit consent for **this call only** (a call-scoped grant revoked when the proxy call ends or errors; it does not "infect" later calls). Without it the network gate stays default-deny and sends no packets. It is **not equivalent to** the CLI's `--allow-network`, which is a startup-time human consent covering the whole process.
- Two execution modes: with elicitation support the form is rendered by the client and `human_brief` never passes through an LLM (`verbatim_present=true`, a hard guarantee); without it the path degrades to agent relay, and `human_brief` always carries `verbatim_present=false` and `relay_disclaimer` (a soft constraint — it does not pretend to be locked).
- **Resume replays the approved snapshot**: on `block` the gate has already fetched the data but does not deliver it; after approval, resume only unlocks delivery and does **not re-query the source** (`verdict_source="decision_snapshot"`). Otherwise, when the source score moves from F to A, a looser fresh verdict would silently replace the strict one a human approved.
- **Consent provenance must be labelled**: without an approval public key, `resolve_decision` is still just an agent-callable tool; the `decision_token` proves "the approval flow was not skipped and left an audit trail", **not that a human pressed the button**. Results carry `consent_provenance: agent_callable_tool` and `consent_verifiable_by_gate: false`. **On the degraded path the hard gate becomes "an agent approves itself" — that is the default state of this design, not a solved problem.**
- Silent degradation is no longer silent: when `mode=auto` but the host injected no handler, the audit log gets an `elicitation_degraded` record (`ELICITATION_UNSUPPORTED` / `handler_not_injected`).
- Results from non-pass sources carry `trust_label.require_warning_prefix=true`, and the `summarize_chat_range` prompt enforces it as the warning prefix — the declaration lives in the data layer, not in prompt goodwill.
- `CHAT_AUDIT_TRUST_WARN=block` can escalate warn to a stop as well; the default lets warn pass (frequent warn stops make people switch the gate off, which is the same as deprecating it).

##### Out-of-band confirmation (turning that default state off)

With `CHAT_AUDIT_APPROVAL_PUBKEY` configured, approval must be signed by **a human in a separate terminal with the private key**; the agent can only carry the signature, never produce it:

```bash
chat-audit-keygen --out-dir ~/.chat-audit          # generate an Ed25519 pair, private key passphrase-encrypted (600)
export CHAT_AUDIT_APPROVAL_PUBKEY=~/.chat-audit/approval_ed25519.pub
# after a block, the human runs this in a separate terminal:
chat-audit-confirm --request req.json > proof.json  # render semantics -> human confirms -> sign, stdout is the proof only
# the agent passes the proof unchanged to resolve_decision(decision_id, "approve", proof)
```

- **No blind signing**: the CLI renders the payload as "operation / target / current verdict / every risk item / semantic summary", so the human signs something they can read; the signature covers exactly that canonical payload.
- **Three checks, all required**: verify the signature + verify `params_hash`/`verdict_hash` match the decision the gate stored + verify the readable summary equals what the gate will execute. Any mismatch -> `PROOF_MISMATCH` and the decision stays `pending`.
- **Nonces enter `_used_nonces`**: Ed25519 is deterministic, so replay defence cannot rely on "a different signature" — only registering used nonces works.
- **A configured key means fail-closed**: a missing proof returns `PROOF_REQUIRED` and never silently falls back to agent self-approval; an unreadable public key is refused too.
- `consent_verifiable_by_gate: true` only after signature verification, and always with `consent_verification_scope: "key_holder_signature"` — it proves "**the key holder signed this semantic payload**", not "a verified person exercised free will". A stolen key, coercion, or a private key in an agent-readable path breaks all of it; passphrase encryption and file permissions are preconditions for it to work, not optional deployment advice.

Full fields, state machine, invariants (I1–I11) and known costs: [trust-gate-contract.md](trust-gate-contract.md).
