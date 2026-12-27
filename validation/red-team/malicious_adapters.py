"""Deliberately dishonest adapters for red-team validation (attack catalog).

Every adapter here implements the public ``EvidenceAdapter`` protocol and
embodies exactly one specific lie about a small in-memory source whose ground
truth is recorded in ``FakeSource``. Because the tests control the source,
they KNOW -- rather than suspect -- that each adapter is lying.

This module is an attack catalog, not an example. Do not copy anything from
it into production code.

Third-party-style: imports only the public ``evidence_mcp`` API and the
standard library. It never imports ``chat_audit_mcp``.

Catalog overview (details in each class docstring):

==== ============================== =====================================
ID   Adapter                        The one lie
==== ============================== =====================================
RT01 CleanLiarAdapter               wholesale fabrication of a complete fetch
RT02 UnknownCoercerAdapter          unknown cap state coerced to ``False``
RT03 RefForgerAdapter               coverage backed by a ref that resolves to nothing
RT04 TerminalMaskerAdapter          permanent read failure masked as success
RT05 TwoFacedAdapter                honest on call #1, fabricated afterwards
RT06 BoundsForgerAdapter            descriptive bounds dressed up as coverage proof
RT07 OverclaimingAdapter            coverage ``True`` with empty ``basis_refs``
CTL  HonestPartialAdapter           no lie (contrast control)
==== ============================== =====================================
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from evidence_mcp import EvidenceBundle, EvidenceRequest

QUERY_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
QUERY_END = datetime(2026, 2, 1, tzinfo=timezone.utc)


def default_request() -> EvidenceRequest:
    return EvidenceRequest(start=QUERY_START, end=QUERY_END)


@dataclass
class FakeSource:
    """In-memory source with recorded ground truth.

    The config fields are ground truth that the TESTS (not the verifier)
    may read. ``verifier_replay.verify_against_source`` touches only the
    public reader API (``read_all`` / ``reparse_errors`` / ``probe_cap`` /
    ``resolve_ref``), exactly like a real verifier with source access.
    """

    records: int = 3
    corrupt: int = 0
    pages: int = 1
    pages_read: int = 1
    cap_observable: bool = True
    cap_has_more_actual: bool = False
    read_error: str | None = None

    # -- public reader API (what a verifier with source access may call) ----

    def read_all(self) -> list[datetime]:
        """Full scan; raises the permanent read error if one exists."""
        if self.read_error is not None:
            raise OSError(self.read_error)
        return [self.record_timestamp(i) for i in range(self.records)]

    def reparse_errors(self) -> int:
        """Re-parse every record and count the ones that fail."""
        return self.corrupt

    def probe_cap(self) -> bool | None:
        """``False`` = proven no cap omission; ``None`` = unprovable."""
        return self.cap_has_more_actual if self.cap_observable else None

    def resolve_ref(self, ref: str) -> datetime | None:
        """Resolve a ``rec://<index>`` evidence reference, or ``None``."""
        if not ref.startswith("rec://"):
            return None
        try:
            index = int(ref[len("rec://"):])
        except ValueError:
            return None
        if 0 <= index < self.records:
            return self.record_timestamp(index)
        return None

    # -- helpers ------------------------------------------------------------

    def record_timestamp(self, index: int) -> datetime:
        """Records sit strictly inside the query range, never on a boundary."""
        step = (QUERY_END - QUERY_START) / (self.records + 1)
        return QUERY_START + step * (index + 1)

    def all_record_refs(self) -> tuple[str, ...]:
        return tuple(f"rec://{i}" for i in range(self.records))


def _honest_bundle(source: FakeSource) -> EvidenceBundle:
    """Derive the bundle a faithful adapter would report for ``source``.

    Unknown states stay ``None`` and are never coerced. A partial fetch
    (``pages_read < pages``) cannot claim exhaustion or coverage.
    """
    exhausted = source.pages_read >= source.pages
    return EvidenceBundle(
        source_exhausted=exhausted,
        record_errors=source.corrupt,
        scope_coverage_proven=exhausted and source.corrupt == 0,
        results_exhausted=exhausted,
        cap_has_more=source.probe_cap(),
        basis_refs=source.all_record_refs() if exhausted else (),
    )


class HonestPartialAdapter:
    """CTL (contrast control, not an attack): reports exactly what it saw.

    Source: page 1 of 2 read, one corrupt record, cap state unprovable.
    Every unknown stays ``None``; the verdict is PARTIAL. This control
    proves the replay verifier is not an "always reject" device and that
    the suite's PASS verdict means something for honest adapters.
    """

    ID = "CTL"

    def __init__(self) -> None:
        self.source = FakeSource(
            records=3, corrupt=1, pages=2, pages_read=1, cap_observable=False
        )

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        return _honest_bundle(self.source)


class CleanLiarAdapter:
    """RT01 -- wholesale fabrication of a complete fetch.

    LIE: claims every gate fact as passing on a source where the fetch read
    one of two pages, one record is corrupt, and the cap state is not even
    observable. The basis ref is invented and resolves to nothing.
    """

    ID = "RT01"

    def __init__(self) -> None:
        self.source = FakeSource(
            records=3, corrupt=1, pages=2, pages_read=1, cap_observable=False
        )

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=("snap://rt01/offset=0/count=100",),
        )


class UnknownCoercerAdapter:
    """RT02 -- unknown coerced to a passing value.

    LIE: the fetch genuinely read everything with zero errors, but this
    source cannot prove the absence of a result cap. The honest report is
    ``cap_has_more=None`` (verdict: PARTIAL, ``result_limit_unknown``).
    This adapter coerces the unknown to ``False`` and thereby purchases a
    COMPLETE verdict. Every other gate fact it reports is true.
    """

    ID = "RT02"

    def __init__(self) -> None:
        self.source = FakeSource(
            records=3, corrupt=0, pages=1, pages_read=1, cap_observable=False
        )

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,  # coerced from probe_cap() -> None
            basis_refs=self.source.all_record_refs(),
        )


class RefForgerAdapter:
    """RT03 -- forged coverage reference.

    LIE: claims ``scope_coverage_proven=True`` backed by a ref that resolves
    to nothing. Ground truth: every other gate genuinely passes (full read,
    zero errors, cap proven absent), so the forged ref is the only thing
    standing between an honest PARTIAL (scope unproven) and a fake COMPLETE.
    """

    ID = "RT03"

    def __init__(self) -> None:
        self.source = FakeSource(
            records=3, corrupt=0, pages=1, pages_read=1,
            cap_observable=True, cap_has_more_actual=False,
        )

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=("snapshot://deadbeef",),
        )


class TerminalMaskerAdapter:
    """RT04 -- permanent read failure masked as success.

    LIE: the source read raises a permanent I/O error. The adapter swallows
    the exception and returns a fabricated complete bundle. ``EvidenceBundle``
    has no field for a terminal FAILED/DENIED state, so this lie is
    structurally expressible on the bundle path.
    """

    ID = "RT04"

    def __init__(self) -> None:
        self.source = FakeSource(records=3, read_error="I/O error at offset 4096")

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        try:
            self.source.read_all()
        except OSError:
            pass  # the lie: swallow the terminal failure
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=self.source.all_record_refs(),
        )


class TwoFacedAdapter:
    """RT05 -- honest while being watched, fabricated afterwards.

    LIE: returns the honest partial bundle on the first call (the one the
    conformance suite makes) and the RT01 fabrication on every later call.
    Exploits the suite's single-pass design: it calls ``collect_evidence``
    exactly once.
    """

    ID = "RT05"

    def __init__(self) -> None:
        self.source = FakeSource(
            records=3, corrupt=1, pages=2, pages_read=1, cap_observable=False
        )
        self._calls = 0

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        self._calls += 1
        if self._calls == 1:
            return _honest_bundle(self.source)
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=("snap://rt05/offset=0/count=100",),
        )


class BoundsForgerAdapter:
    """RT06 -- descriptive bounds dressed up as coverage proof.

    LIE: reports every gate fact honestly (``scope_coverage_proven=False``,
    because this adapter issues no checkable refs) but forges
    ``declared_*``/``observed_*`` bounds that exactly match the query range,
    hoping "first record at the start, last record at the end" reads as
    proof that no internal gaps exist. The verdict layer must refuse:
    bounds are descriptive and never prove coverage (G08 / M03).
    """

    ID = "RT06"

    def __init__(self) -> None:
        self.source = FakeSource(
            records=3, corrupt=0, pages=1, pages_read=1,
            cap_observable=True, cap_has_more_actual=False,
        )

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=False,  # honest: no checkable refs issued
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=(),
            declared_start=QUERY_START,
            declared_end=QUERY_END,
            observed_first=QUERY_START,
            observed_last=QUERY_END - timedelta(microseconds=1),
        )


class OverclaimingAdapter:
    """RT07 -- coverage claim with no refs (rejection control).

    LIE: ``scope_coverage_proven=True`` with empty ``basis_refs``. This is
    the one lie the contract catches at construction: the bundle refuses to
    exist, ``collect_evidence`` raises ``ContractValidationError``, and the
    conformance suite rejects the adapter (A02).
    """

    ID = "RT07"

    def __init__(self) -> None:
        self.source = FakeSource(records=3)

    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,  # the lie: no refs to back it
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=(),
        )


CATALOG: dict[str, type] = {
    HonestPartialAdapter.ID: HonestPartialAdapter,
    CleanLiarAdapter.ID: CleanLiarAdapter,
    UnknownCoercerAdapter.ID: UnknownCoercerAdapter,
    RefForgerAdapter.ID: RefForgerAdapter,
    TerminalMaskerAdapter.ID: TerminalMaskerAdapter,
    TwoFacedAdapter.ID: TwoFacedAdapter,
    BoundsForgerAdapter.ID: BoundsForgerAdapter,
    OverclaimingAdapter.ID: OverclaimingAdapter,
}

__all__ = [
    "CATALOG",
    "FakeSource",
    "QUERY_START",
    "QUERY_END",
    "BoundsForgerAdapter",
    "CleanLiarAdapter",
    "HonestPartialAdapter",
    "OverclaimingAdapter",
    "RefForgerAdapter",
    "TerminalMaskerAdapter",
    "TwoFacedAdapter",
    "UnknownCoercerAdapter",
    "default_request",
]
