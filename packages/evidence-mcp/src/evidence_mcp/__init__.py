"""Reusable, domain-neutral integrity assessment for MCP evidence sources.

Single source of truth for the package version: ``pyproject.toml`` reads it
dynamically via hatch. Bump the version in exactly this file.
"""

__version__ = "0.1.0"

from . import conformance, erc
from .completeness import (
    BasisLabels,
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
    assess_completeness,
)
from .contract import (
    ContractValidationError,
    EvidenceAdapter,
    EvidenceBundle,
    EvidenceRequest,
)

__all__ = [
    "conformance",
    "erc",
    "BasisLabels",
    "CompletenessCategory",
    "FetchStatus",
    "IntegrityAssessment",
    "assess_completeness",
    "ContractValidationError",
    "EvidenceAdapter",
    "EvidenceBundle",
    "EvidenceRequest",
]
