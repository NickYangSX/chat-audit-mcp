"""Reusable, domain-neutral integrity assessment for MCP evidence sources."""

from .completeness import (
    BasisLabels,
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
    assess_completeness,
)

__all__ = [
    "BasisLabels",
    "CompletenessCategory",
    "FetchStatus",
    "IntegrityAssessment",
    "assess_completeness",
]

