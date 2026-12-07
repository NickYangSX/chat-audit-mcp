"""Smallest runnable ERC judgment (no five-gate adapter, no receipt).

Run from a source checkout::

    python packages/evidence-mcp/examples/erc_minimal.py

After installing the wheel, run it from anywhere::

    python -c "import evidence_mcp.erc; print('import ok')"

One requirement, one declaration, one evidence item -> a definite verdict.
A witness that matches the proposition satisfies EXISTS; the same data is NOT
enough to prove ABSENT (a partial source never yields "proven absent").
No network, no LLM, no dependency.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Works both from a source checkout and after installing the wheel: when the
# package is installed this path simply does not exist and is harmless.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from evidence_mcp.erc import (  # noqa: E402
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    run_judgment,
)

SNAPSHOT = "snap-1"
START = "2026-01-01T00:00:00Z"
END = "2026-02-01T00:00:00Z"

requirement = EvidenceRequirement.from_dict(
    {
        "proposition": {
            "type": "EXISTS",
            "match": {"kind": "exact_field", "field": "text", "value": "hello"},
            "range": {"start": START, "end": END},
        }
    }
)

declaration = EvidenceDeclaration.from_dict(
    {
        "coverage_verification": {
            "status": "verified",
            "verified_range": {"start": START, "end": END},
            "basis": {
                "source_snapshot_id": SNAPSHOT,
                "query_range": {"start": START, "end": END},
                "query_filters": [],
                "pagination_exhausted": True,
                "parse_errors": 0,
                "adapter_version": "example-1",
                "verifier_version": "example-1",
                "basis_refs": ["scan://snap-1"],
            },
        },
        "query_verification": {"status": "complete", "reason": "full scan"},
        "gaps": [],
    }
)

witness = EvidenceObject.from_dict(
    {
        "source_id": "chat-export-1",
        "snapshot_id": SNAPSHOT,
        "quote": "hello",
        "span": [0, 5],
        "claim": {"field": "text", "value": "hello"},
        "claim_source": {"snapshot_id": SNAPSHOT, "field_path": "messages[0].text"},
        "match": {"kind": "exact_field", "field": "text", "value": "hello"},
        "extractor_version": "extract-1",
        "quote_verified": True,
        "claim_verified": True,
    }
)

overall, obligations = run_judgment(requirement, declaration, (witness,), SNAPSHOT)
print("overall:", overall.value)
for obligation in obligations:
    print(f"  {obligation.id:<22} {obligation.status.value:<8} {obligation.reason_code.value}")

assert overall.value == "satisfied"
