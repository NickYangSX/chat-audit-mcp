"""Multi-source repository profiling (reviewer line A).

This package collects objective facts from allowlisted external sources and
folds them into labelled inferences. It deliberately keeps two vocabularies
apart:

* :class:`SourceFetchStatus` here describes **whether one outbound source
  request succeeded** — the health of a fetch, not the completeness of a chat
  export. (``evidence_mcp.FetchStatus`` covers the latter; do not conflate.)
* :class:`FactType` values are objective observations. :class:`InferenceType`
  values are conclusions drawn from them, and an inference is only admitted
  when it cites the facts that support it.

All outbound traffic goes through :mod:`chat_audit_mcp.network.egress`'s
``OutboundRequest`` intent abstraction, so chat content can never enter a
request by construction. Returned payloads are wrapped with
``UntrustedData`` provenance before they become facts.
"""

from .evidence import (
    Fact,
    FactType,
    Inference,
    InferenceType,
    SourceFetchStatus,
)

__all__ = [
    "Fact",
    "FactType",
    "Inference",
    "InferenceType",
    "SourceFetchStatus",
]
