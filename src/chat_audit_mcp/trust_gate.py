"""Trust gate — a protocol-level gate and one of the server's two opt-in outbound paths.

This module turns the ``chat-audit-trust`` CLI verdict into something an Agent
cannot walk past. It follows ``docs/trust-gate-contract.md``.

Design dogmas (short form):

* prompt is advice, a token is the gate;
* the gate is the proxy — an Agent never talks to an external source directly;
* block means no forwarding credential exists until a human says so;
* fail-closed on every token anomaly;
* the degraded relay path is *labelled* as degraded, never presented as a
  hard guarantee.

The API key is read into this process only. It never appears in a return
value, an audit line, or an error message. Outbound traffic continues to use
the existing five-piece network barrier via :class:`m8ven.M8venClient`; the
network gate is still default-deny. Per-call consent (``allow_network=true``)
opens it with a call-scoped grant that is revoked as soon as the proxy call
ends — including on error — so consenting to one call never opens the gate
for the next one. Only launch-time operator consent (CLI flag / env var) is
process-scoped.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from chat_audit_mcp import approval, m8ven, trust_check
from chat_audit_mcp import __version__ as _package_version
from chat_audit_mcp.network import audit, gate as net_gate

GATE_VERSION = _package_version
SUPPORTED_OPERATIONS = frozenset({"m8ven_score"})
DEFAULT_TTL_SECONDS = 300

WARN_ENV = "CHAT_AUDIT_TRUST_WARN"
TTL_ENV = "CHAT_AUDIT_TRUST_TTL"
ELICITATION_ENV = "CHAT_AUDIT_TRUST_ELICITATION"
API_KEY_ENV = "M8VEN_API_KEY"

APPROVE = "approve"
DENY = "deny"

# Keys the caller may not smuggle into ``params``: they would silently
# overwrite the real target/operation after the hash has been computed.
_RESERVED_PARAMS = frozenset({"target", "operation"})

# How a human approval was obtained, stated honestly. ``resolve_decision`` is
# an MCP tool, and MCP tools are callable by the Agent alone — so a token
# minted through it proves the *flow* was followed, not that a human pressed
# anything. Only a host-injected elicitation handler renders the form outside
# LLM text generation, and even that trusts the host to be honest.
CONSENT_AGENT_CALLABLE = "agent_callable_tool"
CONSENT_HOST_ELICITATION = "host_elicitation_handler"
# Only an Ed25519 proof the gate can verify may flip consent_verifiable_by_gate.
CONSENT_OUT_OF_BAND = approval.CONSENT_OUT_OF_BAND

_ElicitationHandler = Callable[[dict[str, Any]], str]


class GateError(RuntimeError):
    """Machine-readable gate failure; ``code`` matches the contract error list."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def params_hash(operation: str, params: dict[str, Any]) -> str:
    """Canonical hash of exactly the parameters a decision was made for."""
    canonical = json.dumps(
        {"operation": operation, "params": params},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@dataclass
class _Decision:
    decision_id: str
    operation: str
    p_hash: str
    verdict: str
    human_brief: dict[str, Any]
    state: str                      # pending | approved | rejected | expired | consumed
    created_at: float
    # The exact verdict the human was shown. Resume replays *this*, not a
    # fresh lookup, so a source that got looser between calls cannot dilute
    # the decision a human actually made.
    verdict_obj: Any = None
    decided_at: float | None = None
    token_nonce: str | None = None
    # Hash of the exact verdict the human is asked to approve, plus the request
    # itself. A proof must reproduce both, so it cannot be lifted to a looser
    # verdict or a different operation.
    verdict_hash: str = ""
    approval_request: Any = None
    # The consent claim produced at approval time. Resume replays *this*
    # instead of hard-coding "agent_callable_tool", so an out-of-band signed
    # approval stays visible on the result the Agent actually consumes.
    # None means "approved before this field existed" -> conservative default.
    consent: dict[str, Any] | None = None


@dataclass
class TrustGate:
    """The gate/proxy. One instance owns the process-local signing key.

    ``api_key`` is intentionally not a public attribute in practice: callers
    may pass one, but the default reads the environment once into the instance.
    No method returns it and no audit event contains it.
    """

    api_key: str | None = None
    warn_policy: str | None = None
    ttl_seconds: int | None = None
    elicitation_handler: _ElicitationHandler | None = None
    elicitation_mode: str | None = None
    client: Any | None = None
    evaluator: Callable[[Any], trust_check.TrustVerdict] | None = None
    logger: Any | None = None
    clock: Callable[[], float] = time.time
    # Injectable so tests (and future hardware-key backends) can swap the
    # approval verifier without touching the gate logic.
    approver: Any | None = None

    _secret: bytes = field(default_factory=lambda: os.urandom(32), repr=False)
    _decisions: dict[str, _Decision] = field(default_factory=dict, repr=False)
    _used_nonces: set[str] = field(default_factory=set, repr=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def __post_init__(self) -> None:
        if self.api_key is None:
            # Read once, then keep it only in this in-memory instance.
            self.api_key = os.environ.get(API_KEY_ENV) or None
        self.warn_policy = (self.warn_policy or os.environ.get(WARN_ENV, "pass")).lower()
        if self.warn_policy not in {"pass", "block"}:
            raise ValueError(f"{WARN_ENV} must be 'pass' or 'block'")
        ttl_raw = self.ttl_seconds if self.ttl_seconds is not None else os.environ.get(TTL_ENV)
        self.ttl_seconds = int(ttl_raw) if ttl_raw is not None else DEFAULT_TTL_SECONDS
        if self.ttl_seconds <= 0:
            raise ValueError("trust gate TTL must be positive")
        self.elicitation_mode = (
            self.elicitation_mode or os.environ.get(ELICITATION_ENV, "auto")
        ).lower()
        if self.elicitation_mode not in {"auto", "off"}:
            raise ValueError(f"{ELICITATION_ENV} must be 'auto' or 'off'")
        if self.logger is None:
            self.logger = logging.getLogger("chat-audit-mcp.trust-gate")
        if self.evaluator is None:
            self.evaluator = trust_check.to_verdict
        if self.client is None:
            # Credentials and the client live here, never in the Agent context.
            self.client = m8ven.M8venClient(api_key=self.api_key)
        if self.approver is None:
            # Env pubkey -> Ed25519 verifier (proof required, fail-closed);
            # no pubkey -> the older Agent-callable path, still marked false.
            self.approver = approval.resolve_verifier()

    # -- public API ----------------------------------------------------

    def evaluate(
        self,
        operation: str,
        target: str,
        *,
        params: dict[str, Any] | None = None,
        decision_token: str | None = None,
        allow_network: bool = False,
    ) -> dict[str, Any]:
        """Evaluate an operation and, if allowed, proxy it to the source.

        With ``decision_token`` this is the second (resume) call of the
        degraded path: the token is verified before anything is forwarded.
        Without it this is the first call: block creates a pending decision
        and returns no forwarding credential.
        """
        operation = (operation or "").strip().lower()
        if params:
            clash = _RESERVED_PARAMS.intersection(params)
            if clash:
                # Refuse rather than silently drop: a shadowed target would
                # make the brief show one source while the hash covers another.
                raise GateError(
                    "PARAMS_RESERVED_KEY",
                    f"params 不得包含保留键：{sorted(clash)}；target/operation 必须走独立参数。",
                )
        extra = {"target": target, **params} if params else {"target": target}
        p_hash = params_hash(operation, extra)

        result: dict[str, Any] = {
            "gate_version": GATE_VERSION,
            "operation": operation,
            "target": target,
            "params_hash": p_hash,
        }

        if operation not in SUPPORTED_OPERATIONS:
            self._audit(
                "gate_bypass_attempt",
                operation=operation,
                params_hash=p_hash,
                verdict="n/a",
                reason="unsupported operation",
            )
            raise GateError(
                "GATE_BYPASS_ATTEMPT",
                f"operation {operation!r} is not proxied by this gate; "
                "direct external calls are not permitted.",
            )

        if decision_token:
            # Resume path: verify first, then release the result the gate
            # already obtained on the first call. No second outbound request:
            # re-querying would let a looser re-evaluation replace the verdict
            # the human actually approved.
            decision = self.verify_token(decision_token, operation, p_hash)
            cached = decision.verdict_obj
            if cached is None:
                raise GateError(
                    "DECISION_NOT_FOUND",
                    "该决策没有可复用的判定快照；请重新发起查询。",
                )
            # Replay the consent claim recorded at approval time. An
            # out-of-band signed approval must stay visible here — this is the
            # result the Agent actually consumes. Decisions approved before
            # this field existed fall back to the conservative agent-callable
            # claim, never to a verifiable one.
            consent = decision.consent or {
                "consent_provenance": CONSENT_AGENT_CALLABLE,
                "consent_verifiable_by_gate": False,
                "consent_verification_scope": None,
            }
            result.update({
                "status": "ok",
                "verdict": cached.as_dict(),
                "result": self._public_result(cached),
                "trust_label": self._trust_label(cached, human_approved=True),
                "human_approved": True,
                "decision_id": decision.decision_id,
                "mono": "degraded_two_phase",
                **consent,
                "verdict_source": "decision_snapshot",
            })
            self._audit(
                "gate_forward",
                operation=operation,
                target=target,
                params_hash=p_hash,
                verdict=cached.verdict,
                decision_id=decision.decision_id,
                mono="degraded_two_phase",
                human_approved=True,
                consent_provenance=consent["consent_provenance"],
                consent_verifiable_by_gate=consent.get("consent_verifiable_by_gate", False),
                verdict_source="decision_snapshot",
            )
            return result

        # First call: the gate itself asks the source, then decides whether
        # the answer may be handed to the Agent.
        source = self._proxy_source(target, allow_network=allow_network)
        try:
            verdict = self.evaluator(self._as_payload(source))
        except (TypeError, ValueError, OverflowError, AttributeError, KeyError) as exc:
            # A corrupt/untrusted provider payload must fail closed as a
            # structured block, never leak an internal exception to the Agent.
            self._audit(
                "gate_evaluator_failed",
                operation=operation,
                target=target,
                params_hash=p_hash,
                error_type=type(exc).__name__,
            )
            verdict = trust_check.TrustVerdict(
                trust_check.VERDICT_BLOCK,
                "外部判定数据无法解析，保守拦截",
                None, None, None, None, None,
                {"pass": 0, "info": 0, "warn": 0, "fail": 0}, "",
            )
        effective = self._effective_verdict(verdict)

        if effective != trust_check.VERDICT_BLOCK:
            result.update({
                "status": "ok",
                "verdict": verdict.as_dict(),
                "result": self._public_result(verdict),
                "trust_label": self._trust_label(verdict),
                "human_approved": False,
                "decision_token": None,
                "mono": "none",
            })
            self._audit(
                "gate_forward",
                operation=operation,
                target=target,
                params_hash=p_hash,
                verdict=verdict.verdict,
                effective_verdict=effective,
                mono="none",
                human_approved=False,
            )
            return result

        brief = self._human_brief(verdict, operation, target)
        effective_audit = {
            "operation": operation,
            "target": target,
            "params_hash": p_hash,
            "verdict": verdict.verdict,
        }

        if self.elicitation_mode == "auto" and self.elicitation_handler is not None:
            # Mode A: the client renders the brief. It never passes through
            # LLM text generation, so verbatim_present stays True.
            action = self.elicitation_handler(dict(brief))
            action = (action or "").lower()
            if action == APPROVE:
                decision = self._new_decision(operation, p_hash, verdict, brief)
                token = self._approve_internal(decision)
                decision.state = "consumed"  # single use, and never leaves the gate
                result.update({
                    "status": "ok",
                    "verdict": verdict.as_dict(),
                    "result": self._public_result(verdict),
                    "trust_label": self._trust_label(verdict, human_approved=True),
                    "human_approved": True,
                    "human_brief": brief,
                    "decision_token": None,   # elicitation: token never reaches Agent
                    "mono": "elicitation",
                    "consent_provenance": CONSENT_HOST_ELICITATION,
                    # Still an assertion, not a proof: the handler is injected
                    # by the host, so a dishonest host could auto-approve.
                    "consent_verifiable_by_gate": False,
                })
                self._audit(
                    "trust_decision",
                    **effective_audit,
                    decision_id=decision.decision_id,
                    mono="elicitation",
                    decision_action=APPROVE,
                    human_brief_delivery="elicitation",
                    token_fingerprint=self._fingerprint(token),
                    consent_provenance=CONSENT_HOST_ELICITATION,
                )
                return result
            self._audit(
                "trust_decision",
                **effective_audit,
                mono="elicitation",
                decision_action=DENY,
                human_brief_delivery="elicitation",
            )
            raise GateError("HUMAN_DENIED", "人类在确认表单中拒绝了该操作。")

        # Mode B: degraded relay. The Agent must carry the human's answer back
        # via resolve_decision; the brief is honestly marked as non-verbatim.
        # Record *why* we degraded — a silent fallback into the soft path is
        # exactly the kind of unannounced downgrade this project refuses.
        if self.elicitation_mode == "off":
            degrade_reason, degrade_code = "mode_off", "ELICITATION_DISABLED"
        else:
            degrade_reason, degrade_code = "handler_not_injected", "ELICITATION_UNSUPPORTED"
        self._audit(
            "elicitation_degraded",
            **effective_audit,
            code=degrade_code,
            reason=degrade_reason,
            elicitation_mode=self.elicitation_mode,
            handler_injected=self.elicitation_handler is not None,
            delivery="agent_relay",
            consent_verifiable_by_gate=False,
        )
        brief = self._human_brief(verdict, operation, target, degraded=True)
        decision = self._new_decision(operation, p_hash, verdict, brief)
        self._audit(
            "trust_decision",
            **effective_audit,
            decision_id=decision.decision_id,
            mono="agent_relay",
            decision_action="awaiting",
            human_brief_delivery="agent_relay",
            token_fingerprint=None,
            degrade_reason=degrade_reason,
        )
        result.update({
            "status": "awaiting_human",
            "verdict": verdict.as_dict(),
            "decision_id": decision.decision_id,
            "decision_token": None,   # I1: no credential before approval
            "human_brief": brief,
            "trust_label": self._trust_label(verdict),
            "mono": "agent_relay",
            # What the human is asked to approve, and how this build expects
            # the answer back. The request is not a credential: no token, no
            # key material, nothing the Agent could spend on its own.
            "confirmation_request": decision.approval_request.as_dict(),
            "approval_method": self.approver.mode,
            "approval_requires_proof": bool(self.approver.requires_proof),
            # Honest boundary: nothing has been approved yet, so nothing here
            # is verifiable. The value names the *intended* method only.
            "consent_provenance": self.approver.mode,
            "consent_verifiable_by_gate": False,
            "next_step": (
                "由人类在独立终端用 chat-audit-confirm 签名，再把 proof 交给 "
                "resolve_decision；批准前不得重试代发。"
                if self.approver.requires_proof
                else "由人类确认后调用 resolve_decision；批准前不得重试代发。"
            ),
        })
        return result

    def resolve_decision(
        self, decision_id: str, action: str, proof: str | None = None
    ) -> dict[str, Any]:
        """Record a human decision. Only this path issues a token.

        When ``CHAT_AUDIT_APPROVAL_PUBKEY`` is configured, ``approve`` requires
        an Ed25519 ``proof`` produced by ``chat-audit-confirm`` on the human's
        side. Three checks must all pass: the signature, the hash binding to
        this stored decision, and the readable summary matching what the gate
        will execute. A missing proof is refused — it never falls back to
        Agent self-approval.

        Without a configured key this stays the older Agent-callable path and
        reports ``consent_verifiable_by_gate=false``, because it cannot prove
        a human pressed anything.
        """
        action = (action or "").lower()
        if action not in {APPROVE, DENY}:
            raise GateError(
                "INVALID_DECISION_ACTION",
                f"decision action must be 'approve' or 'deny', got {action!r}",
            )

        with self._lock:
            decision = self._decisions.get(decision_id)
            if decision is None:
                raise GateError("DECISION_NOT_FOUND", f"unknown decision_id: {decision_id}")
            now = self.clock()
            if now - decision.created_at > self.ttl_seconds:
                decision.state = "expired"
                raise GateError("HUMAN_TIMEOUT", "等待人类确认超时，请重新发起查询。")
            if decision.state != "pending":
                raise GateError(
                    "TOKEN_MISMATCH", f"decision {decision_id} is already {decision.state}"
                )

            # An approval must clear the proof chain *before* any state change:
            # a rejected proof leaves the decision pending, not approved.
            consent = (
                self._verify_approval(decision, proof) if action == APPROVE else None
            )

            decision.decided_at = now
            if action == DENY:
                decision.state = "rejected"
                self._audit(
                    "trust_decision",
                    decision_id=decision_id,
                    operation=decision.operation,
                    params_hash=decision.p_hash,
                    verdict=decision.verdict,
                    decision_action=DENY,
                    mono="agent_relay",
                    human_brief_delivery="agent_relay",
                )
                return {
                    "decision_id": decision_id,
                    "status": "denied",
                    "code": "HUMAN_DENIED",
                    "decision_token": None,
                    "consent_provenance": CONSENT_AGENT_CALLABLE,
                    "consent_verifiable_by_gate": False,
                }

            decision.state = "approved"
            # Persist the consent claim so the resume path can replay it
            # faithfully instead of claiming the weaker agent_callable story.
            decision.consent = consent
            token = self._issue_token(decision)
            decision.token_nonce = self._token_nonce(token)
            verified_by_proof = (
                consent["consent_provenance"] == CONSENT_OUT_OF_BAND
            )
            self._audit(
                "trust_decision",
                decision_id=decision_id,
                operation=decision.operation,
                params_hash=decision.p_hash,
                verdict=decision.verdict,
                decision_action=APPROVE,
                mono="out_of_band" if verified_by_proof else "agent_relay",
                human_brief_delivery=(
                    "out_of_band_cli" if verified_by_proof else "agent_relay"
                ),
                token_fingerprint=self._fingerprint(token),
                approval_method=self.approver.mode,
                # Only the fingerprint is logged; the proof itself is never
                # written to the audit trail.
                proof_fingerprint=self._proof_fingerprint(proof),
                consent_provenance=consent["consent_provenance"],
                consent_verifiable_by_gate=consent["consent_verifiable_by_gate"],
            )
            return {
                "decision_id": decision_id,
                "status": "approved",
                "decision_token": token,
                "expires_at": datetime.fromtimestamp(
                    now + self.ttl_seconds, timezone.utc
                ).isoformat().replace("+00:00", "Z"),
                "approval_method": self.approver.mode,
                "proof_fingerprint": self._proof_fingerprint(proof),
                **consent,
            }

    def verify_token(self, token: str | None, operation: str, p_hash: str) -> _Decision:
        """Fail-closed token verification: any anomaly denies the request."""
        if not token:
            raise GateError("TOKEN_MISSING", "该操作需要人类批准后的 decision_token。")
        try:
            payload_part, signature_part = token.split(".", 1)
            payload_bytes = _unb64(payload_part)
            signature = _unb64(signature_part)
            expected = hmac.new(self._secret, payload_bytes, hashlib.sha256).digest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError("bad signature")
            body = json.loads(payload_bytes.decode("utf-8"))
        except (ValueError, KeyError, UnicodeDecodeError, json.JSONDecodeError):
            raise GateError("TOKEN_MISMATCH", "decision_token 无效或签名不符。") from None

        if body.get("operation") != operation or body.get("params_hash") != p_hash:
            raise GateError("TOKEN_MISMATCH", "token 与本次 operation/参数不匹配（批 A 不能干 B）。")

        now = self.clock()
        if float(body.get("expires_at", 0)) <= now:
            raise GateError("TOKEN_EXPIRED", "decision_token 已过期，请重新发起并重新批准。")

        nonce = str(body.get("nonce", ""))
        with self._lock:
            if nonce in self._used_nonces:
                raise GateError("TOKEN_MISMATCH", "decision_token 已被使用，不可重放。")
            decision = self._decisions.get(body.get("decision_id", ""))
            if decision is None:
                raise GateError("DECISION_NOT_FOUND", "token 对应的决策不存在。")
            if decision.state != "approved":
                raise GateError("HUMAN_DENIED", "token 对应的决策并非批准状态。")
            # Consume only after every check passed.
            self._used_nonces.add(nonce)
            decision.state = "consumed"
        return decision

    # -- internals -----------------------------------------------------

    def _verify_approval(
        self, decision: _Decision, proof: str | None
    ) -> dict[str, Any]:
        """Run the proof chain; raise GateError (with a stable code) on failure.

        Order matters: parse and bind *before* the cryptographic check, so a
        proof lifted from a different decision is reported as a mismatch rather
        than as a bad signature, and so the signature is verified over the
        payload the gate actually stored.
        """
        stored = decision.approval_request
        if stored is None:
            raise GateError("PROOF_INVALID", "该决策没有可用的确认请求，无法验证 proof。")

        if proof:
            try:
                submitted, _signature, _fingerprint = approval.parse_proof(proof)
                approval.assert_bound_to_stored(
                    submitted=submitted,
                    stored=stored,
                    stored_verdict_hash=decision.verdict_hash,
                    stored_params_hash=decision.p_hash,
                )
            except approval.ApprovalError as exc:
                self._audit(
                    "trust_proof_rejected",
                    decision_id=decision.decision_id,
                    operation=decision.operation,
                    params_hash=decision.p_hash,
                    verdict=decision.verdict,
                    code=exc.code,
                    approval_method=self.approver.mode,
                    proof_fingerprint=self._proof_fingerprint(proof),
                )
                raise GateError(exc.code, exc.message) from None

        try:
            consent = self.approver.verify(
                request=stored, proof=proof, now=self.clock()
            )
        except approval.ApprovalError as exc:
            self._audit(
                "trust_proof_rejected",
                decision_id=decision.decision_id,
                operation=decision.operation,
                params_hash=decision.p_hash,
                verdict=decision.verdict,
                code=exc.code,
                approval_method=self.approver.mode,
                proof_fingerprint=self._proof_fingerprint(proof),
            )
            raise GateError(exc.code, exc.message) from None

        if proof:
            nonce = stored.nonce
            with self._lock:
                if nonce in self._used_nonces:
                    # Every refusal is a security event — the contract requires
                    # rejected proofs to leave an audit trail, replay included.
                    self._audit(
                        "trust_proof_rejected",
                        decision_id=decision.decision_id,
                        operation=decision.operation,
                        params_hash=decision.p_hash,
                        verdict=decision.verdict,
                        code="PROOF_REPLAY",
                        approval_method=self.approver.mode,
                        proof_fingerprint=self._proof_fingerprint(proof),
                    )
                    raise GateError(
                        "PROOF_REPLAY", "该 proof 的 nonce 已被使用，不可重放。"
                    )
                self._used_nonces.add(nonce)
        return consent

    @staticmethod
    def _proof_fingerprint(proof: str | None) -> str | None:
        """Stable, non-reversible tag so the audit can correlate without leaking."""
        if not proof:
            return None
        return hashlib.sha256(proof.encode("utf-8")).hexdigest()[:16]

    def _new_decision(
        self,
        operation: str,
        p_hash: str,
        verdict: trust_check.TrustVerdict,
        brief: dict[str, Any],
    ) -> _Decision:
        now = self.clock()
        decision_id = "d_" + secrets.token_hex(12)
        # The request is built from the gate's own verdict object — never from
        # anything the Agent supplied — so the human signs exactly what the
        # gate will later execute.
        request = approval.build_request(
            decision_id=decision_id,
            operation=operation,
            target=brief.get("source", {}).get("target", ""),
            verdict_obj=verdict,
            params_hash=p_hash,
            risks=list(brief.get("risk_items", [])),
            nonce=secrets.token_hex(16),
            expires_at=datetime.fromtimestamp(
                now + self.ttl_seconds, timezone.utc
            ).isoformat().replace("+00:00", "Z"),
        )
        with self._lock:
            decision = _Decision(
                decision_id=decision_id,
                operation=operation,
                p_hash=p_hash,
                verdict=verdict.verdict,
                human_brief=brief,
                state="pending",
                created_at=now,
                verdict_obj=verdict,
                verdict_hash=request.verdict_hash,
                approval_request=request,
            )
            self._decisions[decision.decision_id] = decision
            return decision

    def _approve_internal(self, decision: _Decision) -> str:
        """Issue a token for the elicitation path, where it never leaves the gate."""
        with self._lock:
            decision.state = "approved"
            # Host elicitation keeps the brief out of LLM text generation, but
            # the handler is host-supplied — still not verifiable by the gate.
            decision.consent = {
                "consent_provenance": CONSENT_HOST_ELICITATION,
                "consent_verifiable_by_gate": False,
                "consent_verification_scope": None,
            }
            decision.decided_at = self.clock()
            token = self._issue_token(decision)
            decision.token_nonce = self._token_nonce(token)
            return token

    def _issue_token(self, decision: _Decision) -> str:
        now = self.clock()
        body = {
            "decision_id": decision.decision_id,
            "operation": decision.operation,
            "params_hash": decision.p_hash,
            "nonce": secrets.token_hex(16),
            "issued_at": now,
            "expires_at": now + self.ttl_seconds,
        }
        payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sig = hmac.new(self._secret, payload, hashlib.sha256).digest()
        return f"{_b64(payload)}.{_b64(sig)}"

    @staticmethod
    def _token_nonce(token: str) -> str:
        body = json.loads(_unb64(token.split(".", 1)[0]).decode("utf-8"))
        return str(body["nonce"])

    @staticmethod
    def _fingerprint(value: str) -> str:
        return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]

    def _effective_verdict(self, verdict: trust_check.TrustVerdict) -> str:
        if verdict.verdict == trust_check.VERDICT_WARN and self.warn_policy == "block":
            return trust_check.VERDICT_BLOCK
        return verdict.verdict

    def _proxy_source(self, target: str, *, allow_network: bool) -> Any:
        if not net_gate.gate_state().open and not allow_network:
            raise GateError(
                "NETWORK_GATE_CLOSED",
                "网络闸门默认关闭；调用方必须显式 allow_network=true 才会代发外部请求。",
            )
        try:
            if net_gate.gate_state().open:
                # Launch-time consent (CLI flag / env var) already covers
                # this process; no extra grant needed.
                return self.client.score(trust_check.normalize_repo(target))
            # Per-call consent: the grant covers exactly this one proxy call
            # and is revoked on block exit — including on exceptions. Consent
            # for one call never opens the gate for the next call.
            with net_gate.call_scoped_grant(
                consent_by="mcp:trust_gate:explicit-allow-network"
            ):
                return self.client.score(trust_check.normalize_repo(target))
        except m8ven.M8venError as exc:
            raise GateError(exc.code, str(exc)) from exc
        except net_gate.GateClosedError as exc:
            raise GateError("NETWORK_GATE_CLOSED", str(exc)) from exc

    @staticmethod
    def _as_payload(source: Any) -> Any:
        """Unwrap the untrusted envelope; a bare dict is accepted for tests."""
        return getattr(source, "payload", source)

    @staticmethod
    def _public_result(verdict: trust_check.TrustVerdict) -> dict[str, Any]:
        """Return a reviewed summary, not the raw untrusted payload."""
        return {
            "score": verdict.score,
            "grade": verdict.grade,
            "provider_verdict": verdict.provider_verdict,
            "provider_reason": verdict.provider_reason,
            "findings": verdict.findings,
            "reason": verdict.reason,
            "provider_cached_at": verdict.provider_cached_at,
        }

    @staticmethod
    def _trust_label(
        verdict: trust_check.TrustVerdict, *, human_approved: bool = False
    ) -> dict[str, Any]:
        level = verdict.verdict
        prefix = level != trust_check.VERDICT_PASS
        label = f"⚠ 来源可信度 {level}：{verdict.reason}"
        if human_approved:
            label += "（人类已明确批准本次放行）"
        return {
            "level": level,
            "source_verdict": verdict.provider_verdict,
            "score": verdict.score,
            "require_warning_prefix": prefix,
            "label_text": label,
            "human_approved": human_approved,
        }

    @staticmethod
    def _human_brief(
        verdict: trust_check.TrustVerdict,
        operation: str,
        target: str,
        *,
        degraded: bool = False,
    ) -> dict[str, Any]:
        risks: list[dict[str, Any]] = []
        if verdict.findings.get("fail"):
            risks.append({
                "code": "FAIL_FINDINGS",
                "detail": f"上游发现 {verdict.findings['fail']} 个 fail 项",
                "severity": "high",
            })
        if verdict.grade in {"D", "F"}:
            risks.append({
                "code": "GRADE_" + str(verdict.grade),
                "detail": f"上游评级 {verdict.grade}",
                "severity": "high",
            })
        if str(verdict.provider_verdict or "").lower() == "red":
            risks.append({
                "code": "PROVIDER_RED",
                "detail": "上游给出 red 判定",
                "severity": "high",
            })
        if verdict.score is None:
            risks.append({
                "code": "NO_SCORE",
                "detail": "未取得评分，按未验证处理",
                "severity": "high",
            })
        elif verdict.score < 60:
            risks.append({
                "code": "LOW_SCORE",
                "detail": f"score {verdict.score} < 60",
                "severity": "high",
            })
        if not risks:
            risks.append({
                "code": "WARN_POLICY",
                "detail": verdict.reason,
                "severity": "medium",
            })

        brief: dict[str, Any] = {
            "level": "block",
            "headline": "高危险来源，已暂停代发，等待你确认",
            "risk_items": risks,
            "source": {"operation": operation, "target": target},
            "suggested_actions": ["approve_once", "deny", "view_details"],
            "verbatim_present": not degraded,
            "delivery": "agent_relay" if degraded else "elicitation",
        }
        if degraded:
            brief["relay_disclaimer"] = (
                "此转述由 Agent 生成，可能有出入；以 gate 产出的 canonical human_brief 为准。"
            )
        return brief

    def _audit(self, event: str, **fields: Any) -> None:
        # Align with the outbound audit barrier: query strings may carry
        # credentials or fingerprints and must never land in the log. A plain
        # owner/repo target has no query and is left untouched.
        if isinstance(fields.get("target"), str) and "?" in fields["target"]:
            fields["target"] = audit.redact_url(fields["target"])
        record = {
            "event": event,
            "at": utc_now_iso(),
            "gate_version": GATE_VERSION,
            **fields,
        }
        # Never log the key or the token plaintext.
        self.logger.info(json.dumps(record, ensure_ascii=False, sort_keys=True))
