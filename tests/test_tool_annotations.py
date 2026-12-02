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

TOOL_NAMES = ("list_allowed_chats", "get_messages_by_range")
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
        for tool_name in TOOL_NAMES:
            annotations = _tools_by_name()[tool_name].annotations
            self.assertTrue(annotations.read_only_hint)
            self.assertFalse(annotations.destructive_hint)


if __name__ == "__main__":
    unittest.main()
