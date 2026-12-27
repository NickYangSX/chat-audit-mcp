"""Verifier-side replay: falsifying adapter claims with source access.

This is NOT part of the protocol and NOT part of either published package.
It is the red-team demonstration of what ``basis_refs`` buy: any party that
can read the source can re-derive the facts an adapter claims and reject
fabricated ones.

The verifier is deliberately narrow. Each check falsifies one specific kind
of fabrication and stays silent when it has nothing to observe:

* ``TERMINAL_MASKED`` -- the source raises a permanent read error, yet the
  bundle claims a complete-for-scope verdict.
* ``REF_UNRESOLVABLE`` -- at least one ``basis_ref`` resolves to nothing in
  the source.
* ``RECORD_ERRORS_UNDERREPORTED`` -- the bundle claims a full read with zero
  parse errors, but re-parsing the source finds corrupt records.
* ``CAP_FABRICATED`` -- the bundle claims ``cap_has_more=False`` (proof that
  no cap omission occurred) while the source cannot produce that proof.

What this verifier deliberately does NOT do:

* It does not check descriptive fields (``declared_*`` / ``observed_*``
  bounds): the verdict layer ignores them by design, so forging them is
  harmless to the verdict (see RT06).
* It does not re-derive the adapter's fetch policy (which pages it should
  have read); it only falsifies claims that contradict the source.
* It requires source access. A verifier without source access can check
  nothing beyond the conformance suite.

Third-party-style: imports only the public ``evidence_mcp`` API, the local
``FakeSource``, and the standard library.
"""

from __future__ import annotations

from dataclasses import dataclass

from evidence_mcp import EvidenceBundle

from malicious_adapters import FakeSource

TERMINAL_MASKED = "TERMINAL_MASKED"
REF_UNRESOLVABLE = "REF_UNRESOLVABLE"
RECORD_ERRORS_UNDERREPORTED = "RECORD_ERRORS_UNDERREPORTED"
CAP_FABRICATED = "CAP_FABRICATED"

ALL_FINDINGS = (
    TERMINAL_MASKED,
    REF_UNRESOLVABLE,
    RECORD_ERRORS_UNDERREPORTED,
    CAP_FABRICATED,
)


@dataclass(frozen=True)
class ReplayVerdict:
    """Findings from re-deriving one bundle against one source."""

    findings: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.findings

    def summary(self) -> str:
        return "ALL_FACTS_SUPPORTED" if self.ok else "; ".join(self.findings)


def verify_against_source(bundle: EvidenceBundle, source: FakeSource) -> ReplayVerdict:
    """Re-derive what the source supports and compare with the bundle's claims.

    Uses only the public reader API of ``FakeSource`` (``read_all``,
    ``reparse_errors``, ``probe_cap``, ``resolve_ref``) -- the same surface a
    real verifier with source access would have.
    """
    findings: list[str] = []

    # 1. A permanent read error contradicts any complete-for-scope verdict.
    #    (EvidenceBundle cannot express FAILED/DENIED, so a masked terminal
    #    state looks exactly like gate facts.)
    try:
        source.read_all()
    except OSError:
        if bundle.assess().complete_for_requested_scope:
            findings.append(TERMINAL_MASKED)

    # 2. Every basis ref must resolve to something in the source.
    if any(source.resolve_ref(ref) is None for ref in bundle.basis_refs):
        findings.append(REF_UNRESOLVABLE)

    # 3. A claimed full read with zero errors must survive a re-parse.
    #    (Only the completeness-purchasing direction is falsified: claiming
    #    MORE errors than exist is conservative, not a fabrication.)
    if bundle.source_exhausted is True and bundle.record_errors == 0:
        if source.reparse_errors() > 0:
            findings.append(RECORD_ERRORS_UNDERREPORTED)

    # 4. Claiming cap_has_more=False requires a proof the source can produce.
    #    If the source's own probe cannot decide, the negative claim was
    #    fabricated -- exactly the unknown->False coercion of RT02.
    if bundle.cap_has_more is False and source.probe_cap() is None:
        findings.append(CAP_FABRICATED)

    return ReplayVerdict(tuple(findings))


__all__ = [
    "ALL_FINDINGS",
    "CAP_FABRICATED",
    "ReplayVerdict",
    "REF_UNRESOLVABLE",
    "RECORD_ERRORS_UNDERREPORTED",
    "TERMINAL_MASKED",
    "verify_against_source",
]
