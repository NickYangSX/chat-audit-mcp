"""Tool annotations and name-based tool discovery.

MCP directories (and several hosts) reject tools that omit any of the four
annotation hints, and directory reviews require every tool to be referenced by
name from at least one test. This module covers both: it discovers the tools
registered on the module-level MCPServer by name and asserts each one carries
all four boolean hints.
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("CHAT_SOURCE_TIMEZONE", "UTC")

from chat_audit_mcp import server

TOOL_NAMES = (
    "list_allowed_chats",
    "get_messages_by_range",
    "trust_gate",
    "resolve_decision",
)
READ_ONLY_TOOL_NAMES = ("list_allowed_chats", "get_messages_by_range")
STATE_CHANGING_TOOL_NAMES = ("trust_gate", "resolve_decision")
ANNOTATION_HINTS = (
    "read_only_hint",
    "destructive_hint",
    "idempotent_hint",
    "open_world_hint",
)


def _tools_by_name() -> dict[str, object]:
    tools = asyncio.run(server.mcp.list_tools())
    return {tool.name: tool for tool in tools}


class ToolAnnotationTests(unittest.TestCase):
    def test_every_tool_is_registered_by_name(self) -> None:
        tools = _tools_by_name()
        for tool_name in TOOL_NAMES:
            self.assertIn(tool_name, tools)

    def test_every_tool_declares_all_four_annotation_hints(self) -> None:
        for tool_name in TOOL_NAMES:
            tool = _tools_by_name()[tool_name]
            self.assertIsNotNone(
                tool.annotations,
                f"{tool_name} must declare annotations",
            )
            for hint in ANNOTATION_HINTS:
                value = getattr(tool.annotations, hint)
                self.assertIsInstance(
                    value,
                    bool,
                    f"{tool_name}.{hint} must be an explicit bool, got {value!r}",
                )

    def test_read_only_tools_are_annotated_read_only(self) -> None:
        for tool_name in READ_ONLY_TOOL_NAMES:
            annotations = _tools_by_name()[tool_name].annotations
            self.assertTrue(annotations.read_only_hint)
            self.assertFalse(annotations.destructive_hint)

    def test_state_changing_tools_do_not_claim_read_only(self) -> None:
        for tool_name in STATE_CHANGING_TOOL_NAMES:
            annotations = _tools_by_name()[tool_name].annotations
            self.assertFalse(
                annotations.read_only_hint,
                f"{tool_name} mutates decision state; read_only_hint must be false",
            )
            self.assertFalse(annotations.destructive_hint)
            self.assertFalse(
                annotations.idempotent_hint,
                f"{tool_name} is single-use; idempotent_hint must be false",
            )

    def test_outbound_tool_declares_open_world(self) -> None:
        """trust_gate reaches allowlisted external endpoints, so say so.

        Marking it open-world false would be the same class of lie as marking a
        network call read-only: the annotation must describe behaviour, not
        what would look better in a directory review.
        """
        annotations = _tools_by_name()["trust_gate"].annotations
        self.assertTrue(
            annotations.open_world_hint,
            "trust_gate forwards requests to external endpoints; "
            "open_world_hint must be true",
        )

    def test_local_decision_tool_is_not_open_world(self) -> None:
        annotations = _tools_by_name()["resolve_decision"].annotations
        self.assertFalse(
            annotations.open_world_hint,
            "resolve_decision only changes process-local state; "
            "it must not claim external reach it does not have",
        )

    def test_descriptions_disclose_the_outbound_condition(self) -> None:
        tools = _tools_by_name()
        outbound = (tools["trust_gate"].description or "").lower()
        self.assertIn("allow_network", outbound)
        self.assertIn("outbound", outbound)
        local = (tools["resolve_decision"].description or "").lower()
        self.assertIn("outbound request", local)
        self.assertIn("no outbound", local)

    def test_network_counters_separate_parsing_from_outbound(self) -> None:
        """`plugin_network_requests` must not be read as "this plugin never
        makes a request" now that trust_gate can opt in to one."""
        self.assertEqual(server.CHAT_PARSING_NETWORK_REQUESTS, 0)
        self.assertEqual(server.PLUGIN_NETWORK_REQUESTS, 0)
        self.assertIn("opt_in", server.TRUST_GATE_OUTBOUND_POLICY)


if __name__ == "__main__":
    unittest.main()
