"""ERC P0 vertical slice (``docs/erc-p0-plan.md`` §7.7).

Run straight from a source checkout::

    python packages/evidence-mcp/examples/erc_vertical_slice.py

One incomplete five-gate report + one evidence item + two propositions.
``EXISTS`` can reach a definite verdict; ``ABSENT`` must stay
``indeterminate``. No network, no LLM, no third-party dependency; a non-zero
exit code means the §5 acceptance assertion failed.

Honesty boundary: a matching receipt proves internal consistency, not that
the source is authentic. ``input_digest`` is not a signature and no human
approval takes part in this slice.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from evidence_mcp.completeness import assess_completeness  # noqa: E402
from evidence_mcp.erc import (  # noqa: E402
    EvidenceObject,
    EvidenceRequirement,
    OverallStatus,
    QueryVerificationStatus,
    ReplayStatus,
    TimeRange,
    VerificationStatus,
    adapt_completeness,
    build_receipt,
    replay_judgment,
    run_judgment,
    snapshot_payload,
    verify_receipt,
)

SNAPSHOT = "snap-erc-vertical-slice"
START = "2026-01-01T00:00:00Z"
END = "2026-02-01T00:00:00Z"
WITNESS_VALUE = "hello"
OTHER_VALUE = "world"


def make_requirement(prop_type: str, value: str) -> EvidenceRequirement:
    return EvidenceRequirement.from_dict(
        {
            "proposition": {
                "type": prop_type,
                "match": {"kind": "exact_field", "field": "text", "value": value},
                "range": {"start": START, "end": END},
            }
        }
    )


def make_witness() -> EvidenceObject:
    return EvidenceObject.from_dict(
        {
            "source_id": "chat-export-1",
            "snapshot_id": SNAPSHOT,
            "quote": WITNESS_VALUE,
            "span": [0, len(WITNESS_VALUE)],
            "claim": {"field": "text", "value": WITNESS_VALUE},
            "claim_source": {
                "snapshot_id": SNAPSHOT,
                "field_path": "messages[0].text",
            },
            "match": {
                "kind": "exact_field",
                "field": "text",
                "value": WITNESS_VALUE,
            },
            "extractor_version": "extract-1",
            "quote_verified": True,
            "claim_verified": True,
        }
    )


def run_branch(req, declaration, items, label):
    """Full chain: judge -> receipt -> verify -> replay."""
    overall, results = run_judgment(req, declaration, items, SNAPSHOT)
    receipt = build_receipt(
        req,
        declaration,
        items,
        results,
        overall,
        snapshot_id=SNAPSHOT,
        input_snapshot_ref="snapshot://erc-vertical-slice",
    )
    verification = verify_receipt(receipt)
    replay = replay_judgment(
        receipt, lambda: snapshot_payload(req, declaration, items)
    )
    print(
        f"{label:<6} overall={overall.value:<13} "
        f"verify={verification.valid}  replay={replay.status.value}  "
        f"input_digest={receipt.input_digest[:12]}..."
    )
    for item in results:
        print(
            f"         {item.id:<22} {item.status.value:<8} "
            f"{item.reason_code.value}"
        )
    return overall, receipt, verification, replay


def main() -> int:
    # ONE incomplete data set: scope coverage unproven, fetch PARTIAL/truncated.
    report = assess_completeness(
        source_exhausted=True,
        record_errors=0,
        scope_coverage_proven=False,
        results_exhausted=True,
    )
    adaptation = adapt_completeness(
        report,
        snapshot_id=SNAPSHOT,
        query_range=TimeRange(START, END),
        query_filters=(),
        pagination_exhausted=None,  # unknown must NOT become False
        parse_errors=None,  # unknown must NOT become 0
        basis_refs=("scan://snap-erc-vertical-slice",),
        verified_range=TimeRange(START, END),
    )
    declaration = adaptation.declaration
    items = (make_witness(),)

    print("=== ERC P0 vertical slice: one incomplete declaration + one item ===")
    print(
        f"five-gate  : {report.completeness_category.value} / "
        f"fetch_status={report.fetch_status.value} / "
        f"is_truncated={report.is_truncated}"
    )
    print(
        f"adapted    : coverage={declaration.coverage_verification.status.value}, "
        f"query={declaration.query_verification.status.value}"
    )
    print(f"downgrades : {', '.join(adaptation.downgrade_reasons)}")
    print("-" * 78)

    # Same declaration and same evidence; only the proposition changes.
    # ABSENT asks about a DIFFERENT value, so this witness is screened out
    # (§3.5) and is not a counterexample.
    exists_req = make_requirement("EXISTS", WITNESS_VALUE)
    absent_req = make_requirement("ABSENT", OTHER_VALUE)
    exists = run_branch(exists_req, declaration, items, "EXISTS")
    absent = run_branch(absent_req, declaration, items, "ABSENT")

    # §5 / §7.7 acceptance assertions.
    assert (
        declaration.coverage_verification.status
        is VerificationStatus.DECLARED_ONLY
    )
    assert (
        declaration.query_verification.status
        is QueryVerificationStatus.TRUNCATED
    )
    assert exists[0] is OverallStatus.SATISFIED
    assert absent[0] is OverallStatus.INDETERMINATE
    assert exists[2].valid and absent[2].valid
    assert exists[3].status is ReplayStatus.MATCH
    assert absent[3].status is ReplayStatus.MATCH
    assert exists[1].input_digest != absent[1].input_digest
    assert exists[1].execution_fingerprint != absent[1].execution_fingerprint

    print("-" * 78)
    print("Verdict: on the SAME incomplete data, EXISTS -> satisfied,")
    print("ABSENT -> indeterminate. Only a verified + complete declaration")
    print("would let ABSENT reach satisfied; we deliberately keep it incomplete")
    print("so the protocol never claims 'proven absent' from a partial source.")
    print("-" * 78)
    print("Boundary: receipt consistency != source authenticity; input_digest")
    print("is not a signature; no human approval participates in this slice.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
