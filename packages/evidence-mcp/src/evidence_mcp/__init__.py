"""Reusable, domain-neutral integrity assessment for MCP evidence sources."""

from . import erc
from .completeness import (
    BasisLabels,
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
    assess_completeness,
)

__all__ = [
    "erc",
    "BasisLabels",
    "CompletenessCategory",
    "FetchStatus",
    "IntegrityAssessment",
    "assess_completeness",
]
