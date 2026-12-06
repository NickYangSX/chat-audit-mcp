"""Verify fail-closed: resolve_decision(approve) without proof -> PROOF_REQUIRED.

Zero network. A mock client returns an F-grade payload so the gate blocks and
mints a pending decision; then we call resolve_decision with "approve" and
deliberately omit the proof. With CHAT_AUDIT_APPROVAL_PUBKEY configured the
gate must raise GateError(code="PROOF_REQUIRED"), never fall back to
Agent self-approval.

Run:  python tests/verify_proof_required.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp import approval, trust_check
from chat_audit_mcp.trust_gate import TrustGate, GateError

# 1. Ed25519 keypair -> public key to a temp file -> env (fail-closed verifier).
private_pem, public_pem = approval.generate_keypair("test-passphrase-123")
pub_path = os.path.join(tempfile.gettempdir(), "chat_audit_proof_pubkey.pem")
with open(pub_path, "wb") as handle:
    handle.write(public_pem)
os.environ["CHAT_AUDIT_APPROVAL_PUBKEY"] = pub_path


# 2. Mock client: F-grade payload, no network.
class MockClient:
    def score(self, repo):
        return {
            "score": 20,
            "grade": "F",
            "verdict": "red",
            "verdict_reason": "unsafe repo (mock)",
            "badge_state": "caution",
            "findings_summary": {"pass": 0, "info": 0, "warn": 1, "fail": 3},
            "cached_at": "2026-12-06T00:00:00Z",
        }


# 3. Real evaluator; verifier resolved from env pubkey.
gate = TrustGate(client=MockClient(), evaluator=trust_check.to_verdict)

# 4. Block verdict -> pending decision -> decision_id.
result = gate.evaluate("m8ven_score", "malicious/example-repo", allow_network=True)
print("=== evaluate (first call) ===")
print("status               :", result.get("status"))
print("verdict              :", (result.get("verdict") or {}).get("verdict"))
print("decision_id          :", result.get("decision_id"))
print("decision_token       :", result.get("decision_token"))
print("approval_method      :", result.get("approval_method"))
print("approval_requires_proof:", result.get("approval_requires_proof"))
print("consent_provenance   :", result.get("consent_provenance"))
print("consent_verifiable_by_gate:", result.get("consent_verifiable_by_gate"))

decision_id = result["decision_id"]

# 5. resolve_decision approve WITHOUT proof -> expect GateError PROOF_REQUIRED.
print("\n=== resolve_decision(decision_id, 'approve') — proof omitted ===")
try:
    outcome = gate.resolve_decision(decision_id, "approve")
    print("!! NO EXCEPTION (unexpected):", json.dumps(outcome, ensure_ascii=False))
except GateError as exc:
    print("GateError raised (expected):")
    print("  code   :", exc.code)
    print("  message:", str(exc))
    print("\nVERDICT:", "PROOF_REQUIRED" if exc.code == "PROOF_REQUIRED" else f"GOT {exc.code} (unexpected)")
