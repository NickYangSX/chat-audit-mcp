"""Shared fixtures for ERC tests. Not a test module itself."""

from __future__ import annotations

from evidence_mcp.erc import (
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    OverallStatus,
    Obligation,
)
from evidence_mcp.erc.judge import run_judgment

SNAPSHOT = "snap-1"


def proposition(prop_type: str = "EXISTS", value: str = "hello", field: str = "text") -> dict:
    return {
        "type": prop_type,
        "match": {"kind": "exact_field", "field": field, "value": value},
        "range": {"start": "2026-01-01T00:00:00Z", "end": "2026-02-01T00:00:00Z"},
    }


def requirement(
    prop_type: str = "EXISTS", value: str = "hello", field: str = "text"
) -> EvidenceRequirement:
    return EvidenceRequirement.from_dict(
        {"proposition": proposition(prop_type, value, field)}
    )


def declaration(
    coverage: str = "verified", query: str = "complete", covers: bool = True
) -> EvidenceDeclaration:
    end = "2026-02-01T00:00:00Z" if covers else "2026-01-15T00:00:00Z"
    return EvidenceDeclaration.from_dict(
        {
            "coverage_verification": {
                "status": coverage,
                "verified_range": (
                    {"start": "2026-01-01T00:00:00Z", "end": end}
                    if coverage == "verified"
                    else None
                ),
                "basis": {
                    "source_snapshot_id": SNAPSHOT,
                    "query_range": {
                        "start": "2026-01-01T00:00:00Z",
                        "end": "2026-02-01T00:00:00Z",
                    },
                    "query_filters": [],
                    "pagination_exhausted": True,
                    "parse_errors": 0,
                    "adapter_version": "adapter-1",
                    "verifier_version": "verifier-1",
                    "basis_refs": ["scan://snap-1"],
                },
            },
            "query_verification": {"status": query, "reason": ""},
            "gaps": [],
        }
    )


def evidence(
    *, quote_verified: bool = True, claim_verified: bool = True,
    kind: str = "exact_field", value: str = "hello",
    field: str = "text", claim_field: str | None = None, match_field: str | None = None,
    claim_value: str | None = None, match_value: str | None = None,
    quote: str = "hello", span: tuple[int, int] = (0, 5),
    snapshot_id: str = SNAPSHOT,
) -> EvidenceObject:
    return EvidenceObject.from_dict(
        {
            "source_id": "chat-1",
            "snapshot_id": snapshot_id,
            "quote": quote,
            "span": [span[0], span[1]],
            "claim": {
                "field": claim_field if claim_field is not None else field,
                "value": claim_value if claim_value is not None else value,
            },
            "claim_source": {"snapshot_id": snapshot_id, "field_path": "messages[0].text"},
            "match": {
                "kind": kind,
                "field": match_field if match_field is not None else field,
                "value": match_value if match_value is not None else value,
            },
            "extractor_version": "extract-1",
            "quote_verified": quote_verified,
            "claim_verified": claim_verified,
        }
    )


def judge(req: EvidenceRequirement, decl: EvidenceDeclaration, items: tuple[EvidenceObject, ...]):
    return run_judgment(req, decl, items, SNAPSHOT)
