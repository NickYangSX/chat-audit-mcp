from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


class NoNetworkRegressionTests(unittest.TestCase):
    def test_tools_make_no_network_calls_or_local_writes(self) -> None:
        script = textwrap.dedent(
            r"""
            import os
            import sys
            from pathlib import Path

            root = Path(os.environ["CHAT_AUDIT_TEST_ROOT"])
            fixtures = Path(os.environ["CHAT_IMPORT_ROOT"])
            sys.dont_write_bytecode = True
            sys.path.insert(0, str(root / "src"))
            sys.path.insert(0, str(root / "packages" / "evidence-mcp" / "src"))

            violations = []
            write_flags = 0
            for name in ("O_WRONLY", "O_RDWR", "O_CREAT", "O_TRUNC", "O_APPEND"):
                write_flags |= getattr(os, name, 0)

            def audit(event, args):
                if event.startswith("socket.") or event in {
                    "subprocess.Popen", "os.system", "os.posix_spawn", "os.fork",
                    "os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.unlink",
                }:
                    violations.append(event)
                elif event == "open":
                    mode = args[1] if len(args) > 1 else None
                    flags = args[2] if len(args) > 2 else 0
                    if isinstance(mode, str) and any(char in mode for char in "wax+"):
                        violations.append("open:write_mode")
                    elif isinstance(flags, int) and flags & write_flags:
                        violations.append("open:write_flags")

            sys.addaudithook(audit)

            from chat_audit_mcp import server
            from chat_audit_mcp.parsers.qq_json import QQJSONParser

            if server.PLUGIN_NETWORK_REQUESTS != 0:
                raise SystemExit("PLUGIN_NETWORK_REQUESTS must remain zero")

            start = "2026-11-27T09:00:00Z"
            end = "2026-11-27T10:00:00Z"
            server.list_allowed_chats()

            first = server.get_messages_by_range(
                chat_id=server.CHAT_ID, start_time=start, end_time=end,
                page_size=1, max_messages=20,
            )
            if first["integrity"]["next_page_token"]:
                server.get_messages_by_range(
                    chat_id=server.CHAT_ID, start_time=start, end_time=end,
                    page_size=1, max_messages=20,
                    query_id=first["query_id"],
                    continuation_token=first["integrity"]["next_page_token"],
                )

            server.get_messages_by_range(
                chat_id="not-allowed", start_time=start, end_time=end,
            )
            server.get_messages_by_range(
                chat_id=server.CHAT_ID, start_time="invalid", end_time=end,
            )

            original_path = server.SOURCE_PATH
            server.SOURCE_PATH = fixtures / "missing.synthetic.json"
            server.get_messages_by_range(
                chat_id=server.CHAT_ID, start_time=start, end_time=end,
            )

            server.SOURCE_PATH = fixtures / "qq_export.synthetic.jsonl"
            server.PARSER_CLASS = QQJSONParser
            server.PARSER_ID = QQJSONParser.parser_id
            server.PARSER_VERSION = QQJSONParser.parser_version
            server.get_messages_by_range(
                chat_id=server.CHAT_ID, start_time=start, end_time=end,
            )
            server.SOURCE_PATH = original_path

            # Auto detection and multi-chat discovery must remain local-only.
            server.PARSER_CLASS = None
            server.SOURCE_PATH = fixtures / "telegram_export.synthetic.json"
            discovery = server.list_allowed_chats()
            if discovery["discovery"]["parser_id"] != "telegram_json":
                raise SystemExit("automatic Telegram JSON detection failed")
            server.get_messages_by_range(
                chat_id="telegram:private_group:101",
                start_time=start, end_time=end, page_size=1, max_messages=20,
            )

            if violations:
                raise SystemExit("forbidden audit events: " + ", ".join(violations))
            print("NO_NETWORK_AUDIT_OK")
            """
        )
        env = os.environ.copy()
        env.update({
            "CHAT_AUDIT_TEST_ROOT": str(ROOT),
            "CHAT_IMPORT_ROOT": str(FIXTURES),
            "CHAT_FILE_NAME": "qq_export.synthetic.json",
            "CHAT_SOURCE_ID": "synthetic-source",
            "CHAT_ID": "synthetic-chat",
            "CHAT_NAME": "Synthetic chat",
            "CHAT_PARSER": "qq_json",
            "CHAT_SOURCE_TIMEZONE": "UTC",
            "SOURCE_COVERAGE_START": "2026-11-27T08:00:00Z",
            "SOURCE_COVERAGE_END": "2026-11-27T11:00:00Z",
        })
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("NO_NETWORK_AUDIT_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()

