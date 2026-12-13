"""Reference evidence adapters (source-specific, main package only).

These adapters are implementation examples for the public ``evidence_mcp``
contract. They depend only on the top-level ``evidence_mcp`` API; the portable
core never imports this module. Source-specific formats and filters stay here.
"""

from .chat_export import ChatExportAdapter, ChatQueryFacts, ChatScanFacts
from .email_csv import EmailCsvAdapter
from .event_jsonl import EventJsonlAdapter

__all__ = [
    "ChatExportAdapter",
    "ChatScanFacts",
    "ChatQueryFacts",
    "EventJsonlAdapter",
    "EmailCsvAdapter",
]
