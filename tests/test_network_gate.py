"""Network gate tests: default-deny, consent provenance, env variants."""

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import gate  # noqa: E402


class GateDefaultTests(unittest.TestCase):
    def setUp(self):
        gate.close_gate()
        self._saved_env = os.environ.pop(gate.GATE_ENV, None)

    def tearDown(self):
        gate.close_gate()
        if self._saved_env is None:
            os.environ.pop(gate.GATE_ENV, None)
        else:
            os.environ[gate.GATE_ENV] = self._saved_env

    def test_closed_by_default(self):
        state = gate.gate_state()
        self.assertFalse(state.open)
        self.assertIn("default-deny", state.reason)

    def test_assert_gate_open_raises_structured_error(self):
        with self.assertRaises(gate.GateClosedError) as ctx:
            gate.assert_gate_open()
        self.assertEqual(ctx.exception.code, "NETWORK_GATE_CLOSED")
        self.assertIn("--allow-network", str(ctx.exception))
        self.assertIn("CHAT_AUDIT_NETWORK_GATE", str(ctx.exception))

    def test_env_var_opens_gate(self):
        os.environ[gate.GATE_ENV] = "open"
        state = gate.gate_state()
        self.assertTrue(state.open)
        self.assertEqual(state.consent_by, f"env:{gate.GATE_ENV}")
        gate.assert_gate_open()  # must not raise

    def test_env_var_truthy_variants(self):
        for value in ("1", "true", "yes", "OPEN"):
            with self.subTest(value=value):
                os.environ[gate.GATE_ENV] = value
                self.assertTrue(gate.gate_state().open)

    def test_env_var_garbage_stays_closed(self):
        os.environ[gate.GATE_ENV] = "maybe"
        self.assertFalse(gate.gate_state().open)

    def test_explicit_consent_wins_and_carries_provenance(self):
        state = gate.open_gate(consent_by="cli:--allow-network")
        self.assertTrue(state.open)
        self.assertEqual(state.consent_by, "cli:--allow-network")
        # even if the environment says closed, explicit consent wins
        os.environ[gate.GATE_ENV] = "closed"
        self.assertTrue(gate.gate_state().open)

    def test_close_gate_restores_default_deny(self):
        gate.open_gate(consent_by="test")
        gate.close_gate()
        self.assertFalse(gate.gate_state().open)


class CallScopedGrantTests(unittest.TestCase):
    """Consent for one call must never become consent for the process."""

    def setUp(self):
        gate.close_gate()
        self._saved_env = os.environ.pop(gate.GATE_ENV, None)

    def tearDown(self):
        gate.close_gate()
        if self._saved_env is None:
            os.environ.pop(gate.GATE_ENV, None)
        else:
            os.environ[gate.GATE_ENV] = self._saved_env

    def test_grant_opens_gate_only_inside_the_block(self):
        self.assertFalse(gate.gate_state().open)
        with gate.call_scoped_grant(consent_by="test:one-call"):
            state = gate.gate_state()
            self.assertTrue(state.open)
            self.assertEqual(state.consent_by, "test:one-call")
            self.assertIn("call-scoped", state.reason)
            gate.assert_gate_open()  # must not raise inside the block
        self.assertFalse(gate.gate_state().open)
        with self.assertRaises(gate.GateClosedError):
            gate.assert_gate_open()

    def test_grant_closes_even_when_the_body_raises(self):
        with self.assertRaises(RuntimeError):
            with gate.call_scoped_grant(consent_by="test:boom"):
                raise RuntimeError("mid-call failure")
        self.assertFalse(gate.gate_state().open)

    def test_grant_restores_prior_process_level_consent(self):
        gate.open_gate(consent_by="cli:--allow-network")
        with gate.call_scoped_grant(consent_by="test:nested"):
            self.assertEqual(gate.gate_state().consent_by, "test:nested")
        state = gate.gate_state()
        self.assertTrue(state.open)
        self.assertEqual(state.consent_by, "cli:--allow-network")


if __name__ == "__main__":
    unittest.main()
