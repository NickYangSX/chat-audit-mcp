"""Soft-start contract: the server must always reach the stdio handshake.

A directory validator starts the process, sends ``initialize``, and lists
tools. If reading configuration raises at import time, the process dies before
any of that and the listing silently grades a stale snapshot. So configuration
problems must surface at *tool-call* time as a structured ``unconfigured``
result — never as a startup crash.

This module does not weaken fail-closed: each case below also asserts that no
source file is read when the configuration is invalid.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = textwrap.dedent(
    r"""
    import json
    import os
    import sys
    from pathlib import Path

    root = Path(os.environ["CHAT_AUDIT_TEST_ROOT"])
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root / "src"))
    sys.path.insert(0, str(root / "packages" / "evidence-mcp" / "src"))

    fd = os.open(os.environ["PROBE_SENTINEL"], os.O_CREAT | os.O_WRONLY)
    os.close(fd)

    from chat_audit_mcp import server

    opened = []
    real_open = Path.open

    def tracking_open(self, *args, **kwargs):
        opened.append(str(self))
        return real_open(self, *args, **kwargs)

    Path.open = tracking_open

    discovery = server.list_allowed_chats()
    query = server.get_messages_by_range(
        chat_id=server.CHAT_ID,
        start_time="2026-11-27T09:00:00Z",
        end_time="2026-11-27T10:00:00Z",
    )
    Path.open = real_open

    print("PROBE_RESULT:" + json.dumps({
        "config_error": server.CONFIG_ERROR,
        "discovery_status": discovery["discovery"]["status"],
        "discovery_warnings": discovery["discovery"]["warnings"],
        "discovery_items": len(discovery["items"]),
        "query_failure_codes": [r["code"] for r in query["failure_reasons"]],
        "query_failure_stage": [r["stage"] for r in query["failure_reasons"]],
        "query_messages": len(query["messages"]),
        "files_opened": opened,
    }, ensure_ascii=False))
    """
)

# Each case removes every CHAT_*/SOURCE_COVERAGE_* variable and then sets only
# the listed ones, so a case cannot accidentally inherit another's state.
CASES = {
    "default_but_empty_import_root": {},
    "half_coverage": {"SOURCE_COVERAGE_START": "2026-11-27T08:00:00Z"},
    "unsupported_parser": {"CHAT_PARSER": "bogus"},
    "invalid_timezone": {"CHAT_SOURCE_TIMEZONE": "Mars/Olympus"},
    "file_name_escape": {"CHAT_FILE_NAME": "../../etc/passwd"},
}


def _run_case(extra_env: dict[str, str]) -> dict[str, object]:
    workdir = tempfile.mkdtemp(prefix="chat-audit-softstart-")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("CHAT_") and not k.startswith("SOURCE_COVERAGE")
    }
    env.update({
        "CHAT_AUDIT_TEST_ROOT": str(ROOT),
        # An empty directory: no import file and no stray project-level imports/.
        "CHAT_IMPORT_ROOT": workdir,
        "CHAT_SOURCE_TIMEZONE": "UTC",
        "PROBE_SENTINEL": os.path.join(workdir, "import-was-reached"),
    })
    env.update(extra_env)
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"probe crashed (returncode {result.returncode}):\n{result.stderr}"
        )
    for line in result.stdout.splitlines():
        if line.startswith("PROBE_RESULT:"):
            return json.loads(line[len("PROBE_RESULT:"):])
    raise AssertionError(f"probe produced no result line:\n{result.stdout}")


class SoftStartTests(unittest.TestCase):
    def test_every_invalid_config_still_imports_and_reports_unconfigured(self) -> None:
        for name, extra_env in CASES.items():
            with self.subTest(case=name):
                payload = _run_case(extra_env)
                if name == "default_but_empty_import_root":
                    # A missing file is not a config error: the config is valid
                    # and discovery honestly reports that the file is absent.
                    self.assertIsNone(payload["config_error"])
                    self.assertEqual(payload["discovery_status"], "failed")
                    self.assertEqual(
                        payload["query_failure_codes"], ["SOURCE_FILE_NOT_FOUND"]
                    )
                    continue

                self.assertIsInstance(payload["config_error"], str)
                self.assertTrue(payload["config_error"])
                self.assertEqual(payload["discovery_status"], "unconfigured")
                self.assertEqual(payload["discovery_items"], 0)
                self.assertEqual(
                    payload["query_failure_codes"], ["SOURCE_UNCONFIGURED"]
                )
                self.assertEqual(payload["query_failure_stage"], ["configuration"])

    def test_unconfigured_calls_never_read_a_source_file(self) -> None:
        """Fail-closed: an invalid config must not touch any file."""
        for name, extra_env in CASES.items():
            if name == "default_but_empty_import_root":
                continue
            with self.subTest(case=name):
                payload = _run_case(extra_env)
                self.assertEqual(payload["files_opened"], [])
                self.assertEqual(payload["query_messages"], 0)


if __name__ == "__main__":
    unittest.main()
