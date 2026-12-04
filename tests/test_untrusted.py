"""Untrusted-data marker tests: provenance, instruction, immutability."""

import dataclasses
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import untrusted  # noqa: E402


class UntrustedDataTests(unittest.TestCase):
    def test_wrap_sets_provenance_and_instruction(self):
        data = untrusted.wrap_untrusted(
            {"score": 89},
            source="m8ven.score",
            source_url="https://m8ven.ai/api/mcp/score?url=x",
            retrieved_at_utc="2026-12-03T10:00:00Z",
        )
        as_dict = data.as_dict()
        self.assertFalse(as_dict["trusted"])
        self.assertEqual(data.source, "m8ven.score")
        self.assertEqual(as_dict["source_url"], "https://m8ven.ai/api/mcp/score?url=x")
        self.assertEqual(data.payload["score"], 89)

    def test_instruction_warns_against_following_embedded_commands(self):
        data = untrusted.wrap_untrusted(
            {}, source="s", source_url="u", retrieved_at_utc="t"
        )
        self.assertIn("不得执行", data.instruction)
        self.assertIn("不可信", data.instruction)

    def test_frozen_after_construction(self):
        data = untrusted.UntrustedData(
            source="s", source_url="u", retrieved_at_utc="t", payload={}
        )
        with self.assertRaises(dataclasses.FrozenInstanceError):
            data.payload = {"evil": True}

    def test_payload_can_be_a_list_or_scalar(self):
        for payload in (["a", "b"], "plain text", 42):
            with self.subTest(payload=payload):
                data = untrusted.wrap_untrusted(
                    payload, source="s", source_url="u",
                    retrieved_at_utc="t",
                )
                self.assertEqual(data.payload, payload)


if __name__ == "__main__":
    unittest.main()
