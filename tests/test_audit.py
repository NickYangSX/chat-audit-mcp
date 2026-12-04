"""JSON audit-log tests: one line per event, no secrets, silent failures."""

import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import audit  # noqa: E402


def _event(**overrides):
    base = dict(
        action="m8ven.score",
        endpoint_key="m8ven.score",
        target="m8ven.ai/api/mcp/score",
        consent_by="cli:--allow-network",
        result="ok",
        http_status=200,
        bytes_received=1234,
        duration_ms=12,
        detail="final_url=m8ven.ai/api/mcp/score",
    )
    base.update(overrides)
    return audit.AuditEvent(**base)


class AuditLoggerTests(unittest.TestCase):
    def test_emits_one_json_line_per_event(self):
        stream = io.StringIO()
        logger = audit.AuditLogger(stream=stream)
        logger.log(_event())
        lines = stream.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        event = json.loads(lines[0])
        self.assertEqual(event["action"], "m8ven.score")
        self.assertEqual(event["result"], "ok")
        self.assertEqual(event["http_status"], 200)
        self.assertEqual(event["consent_by"], "cli:--allow-network")
        self.assertIn("timestamp", event)

    def test_event_shape_has_no_header_or_key_fields(self):
        # The event schema deliberately has no place for headers/keys.
        event = _event().as_dict(occurred_at_utc="2026-12-03T10:00:00Z")
        self.assertNotIn("headers", event)
        self.assertNotIn("authorization", event)
        self.assertNotIn("api_key", event)

    def test_serialized_output_never_contains_secret_text(self):
        stream = io.StringIO()
        audit.AuditLogger(stream=stream).log(_event())
        text = stream.getvalue()
        self.assertNotIn("Bearer", text)
        self.assertNotIn("m8v_", text)

    def test_redact_url_strips_query_and_scheme(self):
        self.assertEqual(
            audit.redact_url("https://m8ven.ai/api/mcp/score?url=secret&x=1"),
            "m8ven.ai/api/mcp/score",
        )

    def test_redact_url_keeps_host_only_when_no_path(self):
        self.assertEqual(
            audit.redact_url("https://m8ven.ai?token=abc"), "m8ven.ai/"
        )

    def test_logging_failure_is_silent(self):
        class _Boom:
            def write(self, data):
                raise OSError("disk full")

            def flush(self):
                raise OSError("disk full")

        logger = audit.AuditLogger(stream=_Boom())
        logger.log(_event())  # must not raise

    def test_utc_now_iso_ends_with_z(self):
        self.assertTrue(audit.utc_now_iso().endswith("Z"))


if __name__ == "__main__":
    unittest.main()
