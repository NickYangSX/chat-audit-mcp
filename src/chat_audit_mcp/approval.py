"""Out-of-band human approval: Ed25519 proofs the gate can actually verify.

Why asymmetric and not HMAC: the gate itself holds the HMAC key, so it could
forge any "human" approval it wanted. Ed25519 moves the signing secret to the
human side; the gate keeps only a public key. An Agent can relay a proof but
cannot mint one.

What this proves: a registered private key signed the exact canonical payload
rendered to the human, and that payload is the same decision the gate stored.

What this does **not** prove (stated here, not buried in docs):

* that the key holder is a particular person,
* that they were not coerced,
* that the key was not stolen or read by malware on their machine,
* that the machine was actually offline when they signed.

``consent_verification_scope`` is therefore always ``key_holder_signature``,
never ``human``. The passphrase-encrypted private key is a *precondition* for
the scheme to mean anything, not a deployment nicety: if the private key sits
unencrypted in a path the Agent can read, this collapses into self-approval.

The three checks performed on every proof (all must pass, in this order):

1. **Signature** — Ed25519 over the canonical bytes of the request.
2. **Hash binding** — the request's ``params_hash`` / ``verdict_hash`` must
   reproduce from the gate's stored decision, so a proof cannot be lifted to a
   different operation or a looser verdict.
3. **Readable-field consistency** — the human-readable summary must be exactly
   what the gate renders from the stored verdict, so "what the human saw" and
   "what the gate will execute" cannot diverge.

The signature covers the readable fields too, so tampering with them breaks
check 1 even before check 3 runs.

``cryptography`` is imported lazily: a missing wheel must not stop the MCP
server from starting (it must still list tools and answer), it must only make
approval fail closed at decision time.
"""

from __future__ import annotations

import base64
import dataclasses
import datetime as _dt
import hashlib
import json
import os
from typing import Any

PUBKEY_ENV = "CHAT_AUDIT_APPROVAL_PUBKEY"
DEFAULT_KEY_DIR = "~/.chat-audit"
PRIVATE_KEY_NAME = "approval_ed25519"
PUBLIC_KEY_NAME = "approval_ed25519.pub"

CONSENT_OUT_OF_BAND = "out_of_band_signature"
CONSENT_SCOPE_KEY_HOLDER = "key_holder_signature"

REQUEST_VERSION = 1
PROOF_VERSION = 1
DEFAULT_REQUEST_TTL_SECONDS = 300
MIN_PASSPHRASE_LENGTH = 8

# Consent strings this module may emit. The gate must never say "human".
CONSENT_NOTE = (
    "gate 用已登记的公钥数学验证了这份载荷的签名，且载荷与它自己存储的判定逐字段一致。"
    "这证明「持有该私钥的人签了这段语义」，不证明持钥人是谁、是否自愿、密钥是否被窃。"
)


class ApprovalError(Exception):
    """A proof/config problem, always with a stable machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# -- crypto availability (lazy on purpose) ---------------------------------


def _crypto():
    """Import cryptography on demand; raise a structured error if absent."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
            Ed25519PublicKey,
        )
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise ApprovalError(
            "PROOF_UNAVAILABLE",
            "cryptography 未安装，带外签名不可用（已 fail-closed，不会退回 Agent 自批）。",
        ) from exc
    return {
        "InvalidSignature": InvalidSignature,
        "hashes": hashes,
        "serialization": serialization,
        "Ed25519PrivateKey": Ed25519PrivateKey,
        "Ed25519PublicKey": Ed25519PublicKey,
    }


# -- canonical form --------------------------------------------------------


def canonical_bytes(value: Any) -> bytes:
    """Deterministic JSON: sorted keys, no whitespace, UTF-8."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def sha256_hex(value: Any) -> str:
    """Hash of the canonical form — stable across processes and platforms."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    try:
        return base64.b64decode(text.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError) as exc:
        raise ApprovalError("PROOF_MALFORMED", "proof 不是合法的 base64。") from exc


# -- the payload a human signs --------------------------------------------


@dataclasses.dataclass(frozen=True)
class ConfirmationRequest:
    """Exactly what the human is asked to approve, plus its bindings."""

    decision_id: str
    operation: str
    target: str
    verdict: str
    grade: str | None
    score: int | None
    findings: dict[str, int]
    risks: tuple[dict[str, str], ...]
    summary: str
    params_hash: str
    verdict_hash: str
    nonce: str
    expires_at: str
    version: int = REQUEST_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "decision_id": self.decision_id,
            "operation": self.operation,
            "target": self.target,
            "verdict": self.verdict,
            "grade": self.grade,
            "score": self.score,
            "findings": dict(self.findings),
            "risks": [dict(item) for item in self.risks],
            "summary": self.summary,
            "params_hash": self.params_hash,
            "verdict_hash": self.verdict_hash,
            "nonce": self.nonce,
            "expires_at": self.expires_at,
        }

    def canonical(self) -> bytes:
        return canonical_bytes(self.as_dict())

    def expires_at_dt(self) -> _dt.datetime:
        try:
            moment = _dt.datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ApprovalError("PROOF_MALFORMED", "expires_at 不是合法时间戳。") from exc
        if moment.tzinfo is None:
            raise ApprovalError("PROOF_MALFORMED", "expires_at 必须带时区。")
        return moment.astimezone(_dt.timezone.utc)

    @classmethod
    def from_dict(cls, raw: Any) -> "ConfirmationRequest":
        if not isinstance(raw, dict):
            raise ApprovalError("PROOF_MALFORMED", "request 必须是 JSON 对象。")
        expected = {
            "version", "decision_id", "operation", "target", "verdict", "grade",
            "score", "findings", "risks", "summary", "params_hash", "verdict_hash",
            "nonce", "expires_at",
        }
        missing = expected - set(raw)
        if missing:
            raise ApprovalError("PROOF_MALFORMED", f"request 缺字段: {sorted(missing)}")
        # Unknown keys are rejected rather than ignored: a payload that carries
        # fields the gate does not model is not the payload it verified.
        extra = set(raw) - expected
        if extra:
            raise ApprovalError("PROOF_MALFORMED", f"request 含未知字段: {sorted(extra)}")
        if raw["version"] != REQUEST_VERSION:
            raise ApprovalError(
                "PROOF_MALFORMED",
                f"不支持的 request 版本 {raw['version']!r}（期望 {REQUEST_VERSION}）。",
            )
        risks = raw["risks"]
        if not isinstance(risks, list):
            raise ApprovalError("PROOF_MALFORMED", "risks 必须是数组。")
        normalised: list[dict[str, str]] = []
        for item in risks:
            if not isinstance(item, dict) or set(item) != {"code", "detail", "severity"}:
                raise ApprovalError("PROOF_MALFORMED", "risk 项必须是 code/detail/severity。")
            normalised.append({key: str(item[key]) for key in ("code", "detail", "severity")})
        findings = raw["findings"]
        if not isinstance(findings, dict):
            raise ApprovalError("PROOF_MALFORMED", "findings 必须是对象。")
        score = raw["score"]
        if score is not None and not isinstance(score, int):
            raise ApprovalError("PROOF_MALFORMED", "score 必须是整数或 null。")
        for key in ("grade",):
            if raw[key] is not None and not isinstance(raw[key], str):
                raise ApprovalError("PROOF_MALFORMED", f"{key} 必须是字符串或 null。")
        for key in (
            "decision_id", "operation", "target", "verdict", "summary",
            "params_hash", "verdict_hash", "nonce", "expires_at",
        ):
            if not isinstance(raw[key], str) or not raw[key]:
                raise ApprovalError("PROOF_MALFORMED", f"{key} 必须是非空字符串。")
        # Proofs cross a trust boundary too. A non-integer finding must become
        # a structured PROOF_MALFORMED, not a raw ValueError/TypeError that
        # escapes the verifier and surfaces as an internal MCP error.
        normalised_findings: dict[str, int] = {}
        for key, value in findings.items():
            try:
                if isinstance(value, bool):
                    raise ValueError("bool is not a count")
                normalised_findings[str(key)] = int(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ApprovalError(
                    "PROOF_MALFORMED", f"findings[{key!r}] 不是合法计数。"
                ) from exc
        return cls(
            decision_id=raw["decision_id"],
            operation=raw["operation"],
            target=raw["target"],
            verdict=raw["verdict"],
            grade=raw["grade"],
            score=score,
            findings=normalised_findings,
            risks=tuple(normalised),
            summary=raw["summary"],
            params_hash=raw["params_hash"],
            verdict_hash=raw["verdict_hash"],
            nonce=raw["nonce"],
            expires_at=raw["expires_at"],
        )


def render_summary(
    operation: str,
    target: str,
    verdict: str,
    grade: str | None,
    score: int | None,
    risks: tuple[dict[str, str], ...] | list[dict[str, str]],
) -> str:
    """The single human-readable line both sides must agree on.

    Deterministic and built only from fields the payload carries, so the CLI
    can recompute it (catching a payload whose prose disagrees with its data)
    and the gate can recompute it too (catching a mismatch with what it stored).
    """
    detail: list[str] = []
    if grade:
        detail.append(f"评级 {grade}")
    if score is not None:
        detail.append(f"分数 {score}")
    head = f"批准：执行 {operation}，对象 {target}，上游判定 {verdict}"
    if detail:
        head += "（" + "，".join(detail) + "）"
    head += f"，风险项 {len(risks)} 个"
    return head


def build_request(
    *,
    decision_id: str,
    operation: str,
    target: str,
    verdict_obj: Any,
    params_hash: str,
    risks: list[dict[str, str]],
    nonce: str,
    expires_at: str,
) -> ConfirmationRequest:
    """Build the request from the gate's stored verdict (never from the Agent)."""
    findings = {str(k): int(v) for k, v in (verdict_obj.findings or {}).items()}
    risk_tuple = tuple(
        {
            "code": str(item.get("code", "")),
            "detail": str(item.get("detail", "")),
            "severity": str(item.get("severity", "")),
        }
        for item in risks
    )
    return ConfirmationRequest(
        decision_id=decision_id,
        operation=operation,
        target=target,
        verdict=verdict_obj.verdict,
        grade=verdict_obj.grade,
        score=verdict_obj.score,
        findings=findings,
        risks=risk_tuple,
        summary=render_summary(
            operation, target, verdict_obj.verdict, verdict_obj.grade,
            verdict_obj.score, risk_tuple,
        ),
        params_hash=params_hash,
        verdict_hash=sha256_hex(verdict_obj.as_dict()),
        nonce=nonce,
        expires_at=expires_at,
    )


# -- keys ------------------------------------------------------------------


def generate_keypair(passphrase: str) -> tuple[bytes, bytes]:
    """Return (encrypted private PEM, public PEM). Never writes to disk."""
    if not passphrase or len(passphrase) < MIN_PASSPHRASE_LENGTH:
        raise ApprovalError(
            "PASSPHRASE_TOO_WEAK",
            f"私钥口令至少 {MIN_PASSPHRASE_LENGTH} 个字符——它是「Agent 拿不到私钥」"
            "的唯一依赖，不是可选项。",
        )
    crypto = _crypto()
    key = crypto["Ed25519PrivateKey"].generate()
    private_pem = key.private_bytes(
        encoding=crypto["serialization"].Encoding.PEM,
        format=crypto["serialization"].PrivateFormat.PKCS8,
        encryption_algorithm=crypto["serialization"].BestAvailableEncryption(
            passphrase.encode("utf-8")
        ),
    )
    public_pem = key.public_key().public_bytes(
        encoding=crypto["serialization"].Encoding.PEM,
        format=crypto["serialization"].PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def load_private_key(private_pem: bytes, passphrase: str):
    crypto = _crypto()
    try:
        key = crypto["serialization"].load_pem_private_key(
            private_pem, password=passphrase.encode("utf-8")
        )
    except (ValueError, TypeError) as exc:
        raise ApprovalError(
            "PASSPHRASE_INVALID", "私钥无法解密：口令错误或文件不是加密的 Ed25519 私钥。"
        ) from exc
    if not isinstance(key, crypto["Ed25519PrivateKey"]):
        raise ApprovalError("KEY_UNSUPPORTED", "私钥不是 Ed25519。")
    return key


def load_public_key(public_pem: bytes):
    crypto = _crypto()
    try:
        key = crypto["serialization"].load_pem_public_key(public_pem)
    except ValueError as exc:
        raise ApprovalError("KEY_UNSUPPORTED", "公钥文件无法解析。") from exc
    if not isinstance(key, crypto["Ed25519PublicKey"]):
        raise ApprovalError("KEY_UNSUPPORTED", "公钥不是 Ed25519。")
    return key


def key_fingerprint(key) -> str:
    """Short fingerprint of the raw public bytes, for human eyeballing."""
    crypto = _crypto()
    raw = key.public_bytes(
        encoding=crypto["serialization"].Encoding.Raw,
        format=crypto["serialization"].PublicFormat.Raw,
    )
    return hashlib.sha256(raw).hexdigest()[:16]


def configured_public_key_path() -> str | None:
    value = os.environ.get(PUBKEY_ENV, "").strip()
    return value or None


# -- signing / verification ------------------------------------------------


def sign_request(request: ConfirmationRequest, private_key) -> str:
    """Return the proof blob: signed payload + signature + key fingerprint."""
    signature = private_key.sign(request.canonical())
    return json.dumps(
        {
            "version": PROOF_VERSION,
            "request": request.as_dict(),
            "signature": _b64e(signature),
            "key_fingerprint": key_fingerprint(private_key.public_key()),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def parse_proof(proof: str) -> tuple[ConfirmationRequest, bytes, str | None]:
    if not isinstance(proof, str) or not proof.strip():
        raise ApprovalError("PROOF_MALFORMED", "proof 为空。")
    try:
        body = json.loads(proof)
    except json.JSONDecodeError as exc:
        raise ApprovalError("PROOF_MALFORMED", "proof 不是合法 JSON。") from exc
    if not isinstance(body, dict):
        raise ApprovalError("PROOF_MALFORMED", "proof 必须是 JSON 对象。")
    expected = {"version", "request", "signature", "key_fingerprint"}
    if set(body) != expected:
        raise ApprovalError(
            "PROOF_MALFORMED",
            f"proof 字段不匹配：缺 {sorted(expected - set(body))}，"
            f"多 {sorted(set(body) - expected)}",
        )
    if body["version"] != PROOF_VERSION:
        raise ApprovalError("PROOF_MALFORMED", "不支持的 proof 版本。")
    request = ConfirmationRequest.from_dict(body["request"])
    signal = _b64d(body["signature"])
    fingerprint = body["key_fingerprint"]
    if not isinstance(fingerprint, str):
        raise ApprovalError("PROOF_MALFORMED", "key_fingerprint 必须是字符串。")
    return request, signal, fingerprint


# -- verifiers -------------------------------------------------------------


class AgentCallableVerifier:
    """The pre-C path: flow-enforcing, explicitly not human-verifying."""

    mode = "agent_callable_tool"
    requires_proof = False

    def describe(self) -> dict[str, Any]:
        return {
            "approval_method": self.mode,
            "approval_requires_proof": False,
            "consent_provenance": "agent_callable_tool",
            "consent_verifiable_by_gate": False,
            "consent_note": (
                "未配置审批公钥：resolve_decision 是可被 Agent 调用的 MCP 工具，"
                "token 只证明流程走完并留痕，不证明真人批准。"
            ),
        }

    def verify(self, *, request: ConfirmationRequest, proof: str | None, now: float):
        if proof:
            # A proof nobody can verify must not be accepted as evidence.
            raise ApprovalError(
                "PROOF_INVALID",
                f"未配置 {PUBKEY_ENV}，无法验证 proof；拒绝把不可验证的签名当作证据。",
            )
        return {
            "consent_provenance": "agent_callable_tool",
            "consent_verifiable_by_gate": False,
            "consent_verification_scope": None,
            "consent_note": (
                "resolve_decision 是可被 Agent 调用的 MCP 工具。本 token 证明批准流程被"
                "走完并留下审计痕，不证明真人按下了按钮。"
            ),
        }


class SignatureVerifier:
    """Ed25519 verifier: gate holds only the public key."""

    mode = CONSENT_OUT_OF_BAND
    requires_proof = True

    def __init__(self, public_key: Any = None, *, load_error: ApprovalError | None = None):
        self._public_key = public_key
        self._load_error = load_error
        self._fingerprint = key_fingerprint(public_key) if public_key is not None else None

    @classmethod
    def from_env(cls) -> "SignatureVerifier":
        path = configured_public_key_path()
        if path is None:
            return cls(load_error=ApprovalError("PROOF_INVALID", "未配置公钥。"))
        try:
            with open(os.path.expanduser(path), "rb") as handle:
                key = load_public_key(handle.read())
        except OSError as exc:
            return cls(
                load_error=ApprovalError(
                    "PROOF_INVALID",
                    f"{PUBKEY_ENV} 指向的公钥无法读取（{exc.strerror or exc}）；"
                    "配置了公钥即要求签名，读取失败一律拒绝，不退回 Agent 自批。",
                )
            )
        except ApprovalError as exc:
            return cls(load_error=exc)
        return cls(key)

    @property
    def fingerprint(self) -> str | None:
        return self._fingerprint

    def describe(self) -> dict[str, Any]:
        return {
            "approval_method": self.mode,
            "approval_requires_proof": True,
            "consent_provenance": CONSENT_OUT_OF_BAND,
            "consent_verifiable_by_gate": True,
            "consent_verification_scope": CONSENT_SCOPE_KEY_HOLDER,
            "consent_note": CONSENT_NOTE,
            "approval_key_fingerprint": self._fingerprint,
        }

    def verify(self, *, request: ConfirmationRequest, proof: str | None, now: float):
        if self._load_error is not None:
            raise self._load_error
        if not proof:
            raise ApprovalError(
                "PROOF_REQUIRED",
                f"已配置 {PUBKEY_ENV}，approve 必须携带 chat-audit-confirm 生成的 proof；"
                "缺 proof 一律拒绝（不会静默退回 Agent 自批）。",
            )
        parsed, signature, fingerprint = parse_proof(proof)
        if fingerprint != self._fingerprint:
            raise ApprovalError(
                "PROOF_INVALID",
                f"proof 的签名密钥指纹 {fingerprint!r} 与已登记公钥 "
                f"{self._fingerprint!r} 不符。",
            )
        crypto = _crypto()
        try:
            self._public_key.verify(signature, parsed.canonical())
        except crypto["InvalidSignature"] as exc:
            raise ApprovalError(
                "PROOF_INVALID", "签名不成立：载荷被改动，或不是该私钥签的。"
            ) from exc
        if parsed.expires_at_dt().timestamp() <= now:
            raise ApprovalError(
                "PROOF_EXPIRED", "确认请求已过期，请重新发起查询并重新确认。"
            )
        return {
            "consent_provenance": CONSENT_OUT_OF_BAND,
            "consent_verifiable_by_gate": True,
            "consent_verification_scope": CONSENT_SCOPE_KEY_HOLDER,
            "consent_note": CONSENT_NOTE,
        }


def resolve_verifier(override: Any | None = None):
    """Pick the verifier: explicit override > env pubkey > agent-callable."""
    if override is not None:
        return override
    if configured_public_key_path() is not None:
        return SignatureVerifier.from_env()
    return AgentCallableVerifier()


# -- shared binding check (used by the gate) -------------------------------


def assert_bound_to_stored(
    *,
    submitted: ConfirmationRequest,
    stored: ConfirmationRequest,
    stored_verdict_hash: str,
    stored_params_hash: str,
) -> None:
    """Check 2 + check 3: the payload must be *this* decision, not a cousin.

    Signature validity alone is not enough — a valid signature over decision A
    would otherwise unlock decision B, or unlock a looser verdict.
    """
    if submitted.decision_id != stored.decision_id:
        raise ApprovalError(
            "PROOF_MISMATCH",
            f"proof 属于决策 {submitted.decision_id}，与本次 {stored.decision_id} 不符"
            "（批 A 不能干 B）。",
        )
    if submitted.params_hash != stored_params_hash:
        raise ApprovalError(
            "PROOF_MISMATCH", "proof 的 params_hash 与本次操作参数不一致。"
        )
    if submitted.verdict_hash != stored_verdict_hash:
        raise ApprovalError(
            "PROOF_MISMATCH",
            "proof 的 verdict_hash 与该决策存储的判定不一致（不允许用更宽松的判定替代）。",
        )
    if submitted.nonce != stored.nonce:
        raise ApprovalError("PROOF_MISMATCH", "proof 的 nonce 与该确认请求不一致。")
    # Readable fields: what the human read must equal what the gate stored.
    expected = render_summary(
        stored.operation, stored.target, stored.verdict, stored.grade,
        stored.score, stored.risks,
    )
    if submitted.summary != expected:
        raise ApprovalError(
            "PROOF_MISMATCH",
            "proof 中人类可读摘要与 gate 存储的判定不一致——人类看到的语义与实际执行"
            "的操作不是同一件事。",
        )
    if submitted.target != stored.target or submitted.operation != stored.operation:
        raise ApprovalError(
            "PROOF_MISMATCH", "proof 的 operation/target 与该决策不一致。"
        )
    if submitted.as_dict() != stored.as_dict():
        raise ApprovalError(
            "PROOF_MISMATCH", "proof 载荷与 gate 存储的确认请求逐字段不一致。"
        )
