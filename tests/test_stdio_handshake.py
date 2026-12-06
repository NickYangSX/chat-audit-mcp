"""End-to-end stdio handshake: what an MCP host actually does first.

A directory validator starts the process, sends ``initialize``, then asks for
the tool list. If any of that fails, the listing falls back to reading a stale
commit and every "tools detected" finding describes a snapshot that no longer
exists. So the handshake is a contract, not a smoke test.

These tests spawn the real entry point as a subprocess and speak raw JSON-RPC
over stdio — no client library, no mocks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp import __version__ as PACKAGE_VERSION  # noqa: E402

EXPECTED_TOOLS = {
    "list_allowed_chats",
    "get_messages_by_range",
    "trust_gate",
    "resolve_decision",
    "profile_repository",  # reviewer line A: multi-source profiling
}
PROTOCOL_VERSION = "2024-11-05"


def _child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("CHAT_") and not k.startswith("SOURCE_COVERAGE")
    }
    env["PYTHONPATH"] = os.pathsep.join([
        str(ROOT / "src"),
        str(ROOT / "packages" / "evidence-mcp" / "src"),
    ])
    if extra:
        env.update(extra)
    return env


class StdioHandshakeTests(unittest.TestCase):
    def _handshake(self, extra_env: dict[str, str] | None = None) -> dict[str, object]:
        workdir = tempfile.mkdtemp(prefix="chat-audit-handshake-")
        proc = subprocess.Popen(
            [sys.executable, "-m", "chat_audit_mcp.server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=workdir,
            env=_child_env(extra_env),
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        try:
            proc.stdin.write(json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "handshake-test", "version": "0"},
                },
            }) + "\n")
            proc.stdin.flush()

            init_line = proc.stdout.readline()
            if not init_line:
                _, err = proc.communicate(timeout=10)
                raise AssertionError(
                    "server died before answering initialize; stderr:\n" + (err or "")
                )
            init = json.loads(init_line)
            self.assertEqual(init["id"], 1)
            self.assertEqual(
                init["result"]["protocolVersion"], PROTOCOL_VERSION
            )

            proc.stdin.write(json.dumps({
                "jsonrpc": "2.0", "method": "notifications/initialized", "params": {},
            }) + "\n")
            proc.stdin.write(json.dumps({
                "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {},
            }) + "\n")
            proc.stdin.flush()

            tools = None
            for _ in range(4):
                line = proc.stdout.readline()
                if not line:
                    break
                message = json.loads(line)
                if message.get("id") == 2:
                    tools = message["result"]["tools"]
                    break
            self.assertIsNotNone(tools, "no tools/list response")

            return {
                "server": init["result"]["serverInfo"],
                "tools": {tool["name"]: tool for tool in tools},
            }
        finally:
            proc.terminate()
            try:
                proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()

    def test_unconfigured_host_still_reaches_the_handshake(self) -> None:
        """Empty cwd, no CHAT_* env: the validator's exact starting point."""
        result = self._handshake()
        self.assertEqual(set(result["tools"]), EXPECTED_TOOLS)
        self.assertEqual(result["server"]["name"], "chat-audit-mcp")
        # Sourced from __init__.py, the single source of truth: the handshake
        # must advertise the same version the wheel was built with.
        self.assertEqual(result["server"]["version"], PACKAGE_VERSION)
        self.assertTrue(PACKAGE_VERSION)

    def test_invalid_config_does_not_block_the_handshake(self) -> None:
        """Config errors must surface at call time, not before initialize."""
        for env in (
            {"SOURCE_COVERAGE_START": "2026-01-01T00:00:00Z"},
            {"CHAT_PARSER": "bogus"},
            {"CHAT_SOURCE_TIMEZONE": "Mars/Olympus"},
        ):
            with self.subTest(env=env):
                result = self._handshake(env)
                self.assertEqual(set(result["tools"]), EXPECTED_TOOLS)

    def test_handshake_exposes_honest_annotations(self) -> None:
        """The listing must show the outbound side effect, not hide it."""
        tools = self._handshake()["tools"]

        for name in ("list_allowed_chats", "get_messages_by_range"):
            annotations = tools[name]["annotations"]
            self.assertTrue(annotations["readOnlyHint"])
            self.assertFalse(annotations["destructiveHint"])

        gate = tools["trust_gate"]["annotations"]
        self.assertFalse(gate["readOnlyHint"])
        self.assertFalse(gate["idempotentHint"])
        self.assertTrue(gate["openWorldHint"])

        decision = tools["resolve_decision"]["annotations"]
        self.assertFalse(decision["readOnlyHint"])
        self.assertFalse(decision["openWorldHint"])


if __name__ == "__main__":
    unittest.main()
