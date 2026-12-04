"""Intent-abstraction layer tests: OutboundRequest construction and execution.

These prove the outbound request is built from a *whitelisted action + a
format-constrained target*, never from chat content (a structural guarantee:
the request type has no field for chat content at all), and that format
violations are rejected before any request exists. See
docs/ideal-alignment-assessment.md §1 and docs/trust-gate-contract.md §12.
"""

import dataclasses
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import egress, gate  # noqa: E402


class OutboundRequestStructureTests(unittest.TestCase):
    """Structural guarantee: the request type carries no chat-content field."""

    def test_fields_are_exactly_action_and_target(self):
        names = {f.name for f in dataclasses.fields(egress.OutboundRequest)}
        self.assertEqual(names, {"action", "target"})

    def test_no_chat_content_field_exists(self):
        names = {f.name for f in dataclasses.fields(egress.OutboundRequest)}
        for forbidden in ("content", "message", "chat", "text", "speaker", "body", "raw", "payload"):
            self.assertNotIn(
                forbidden, names,
                f"OutboundRequest must not carry a {forbidden!r} field — that would "
                f"let chat content enter the request-construction input set",
            )

    def test_ecosystem_whitelist_is_finite_explicit_set(self):
        # The whitelist is a fixed, enumerated set — NOT "any non-empty string
        # passes". Otherwise the ecosystem field would be a bypass that encodes
        # arbitrary data into the outbound body under the name "whitelisted".
        self.assertIsInstance(egress._OSV_ECOSYSTEMS, frozenset)
        self.assertGreater(len(egress._OSV_ECOSYSTEMS), 0)
        for eco in egress._OSV_ECOSYSTEMS:
            self.assertIsInstance(eco, str)
            self.assertTrue(eco, "ecosystem whitelist contains an empty string")


class BuildOutboundRequestTests(unittest.TestCase):
    def test_valid_repo_target(self):
        req = egress.build_outbound_request("github_repo_metadata", "acme/tool")
        self.assertEqual(req.action, "github_repo_metadata")
        self.assertEqual(req.target, "acme/tool")

    def test_valid_repo_target_with_dots_and_underscores(self):
        req = egress.build_outbound_request("github_repo_metadata", "ac.me/my_tool")
        self.assertEqual(req.target, "ac.me/my_tool")

    def test_valid_package_target_with_version(self):
        req = egress.build_outbound_request("osv_vulnerabilities", "PyPI:requests:2.0.0")
        self.assertEqual(req.target, "PyPI:requests:2.0.0")

    def test_valid_package_target_without_version(self):
        req = egress.build_outbound_request("osv_vulnerabilities", "npm:lodash")
        self.assertEqual(req.target, "npm:lodash")

    def test_action_not_in_whitelist_rejected(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_outbound_request("fetch_arbitrary_url", "acme/tool")
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")
        self.assertIn("not in whitelist", str(ctx.exception))

    def test_repo_target_missing_slash_rejected(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_outbound_request("github_repo_metadata", "acme")
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")

    def test_repo_target_with_spaces_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("github_repo_metadata", "ac me/tool")

    def test_repo_target_extra_slash_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("github_repo_metadata", "a/b/c")

    def test_package_target_missing_colon_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("osv_vulnerabilities", "PyPI")

    def test_package_target_unknown_ecosystem_rejected(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_outbound_request("osv_vulnerabilities", "Evil:pkg")
        self.assertIn("unknown ecosystem", str(ctx.exception))

    def test_package_target_empty_name_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("osv_vulnerabilities", "PyPI:")

    def test_package_target_empty_version_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("osv_vulnerabilities", "PyPI:requests:")

    def test_repo_target_smuggling_into_package_action_rejected(self):
        # A package action must reject a repo-shaped target.
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("osv_vulnerabilities", "acme/tool")

    def test_package_target_smuggling_into_repo_action_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("github_repo_metadata", "PyPI:requests")

    def test_npm_scoped_name_accepted(self):
        # @scope/name is a valid npm package name; the charset allows "@".
        req = egress.build_outbound_request("osv_vulnerabilities", "npm:@scope/lodash")
        self.assertEqual(req.target, "npm:@scope/lodash")

    def test_valid_semver_version_accepted(self):
        # semver pre-release/build metadata uses + ~ . - — all in the charset.
        req = egress.build_outbound_request("osv_vulnerabilities", "PyPI:pkg:1.2.3+rc.1")
        self.assertEqual(req.target, "PyPI:pkg:1.2.3+rc.1")

    def test_package_name_too_long_rejected(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_outbound_request("osv_vulnerabilities", f"PyPI:{'a'*129}")
        self.assertIn("1-128 chars", str(ctx.exception))

    def test_package_name_with_invalid_chars_rejected(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("osv_vulnerabilities", "PyPI:bad name")

    def test_package_version_too_long_rejected(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_outbound_request("osv_vulnerabilities", f"PyPI:pkg:{'1'*65}")
        self.assertIn("1-64 chars", str(ctx.exception))

    def test_package_version_with_invalid_chars_rejected(self):
        # control character not in the version charset
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_outbound_request("osv_vulnerabilities", "PyPI:pkg:1.0\nevil")


class ResolveOutboundTests(unittest.TestCase):
    def test_repo_resolves_to_owner_repo_params(self):
        req = egress.build_outbound_request("github_repo_metadata", "acme/tool")
        key, params = egress.resolve_outbound(req)
        self.assertEqual(key, "github.repo")
        self.assertEqual(params, {"owner": "acme", "repo": "tool"})

    def test_package_with_version_resolves(self):
        req = egress.build_outbound_request("osv_vulnerabilities", "PyPI:requests:2.0.0")
        key, params = egress.resolve_outbound(req)
        self.assertEqual(key, "osv.query")
        self.assertEqual(params, {"ecosystem": "PyPI", "name": "requests", "version": "2.0.0"})

    def test_package_without_version_omits_version_key(self):
        req = egress.build_outbound_request("osv_vulnerabilities", "npm:lodash")
        key, params = egress.resolve_outbound(req)
        self.assertEqual(params, {"ecosystem": "npm", "name": "lodash"})
        self.assertNotIn("version", params)


class PostBodyTests(unittest.TestCase):
    def test_osv_body_has_package_and_version(self):
        body = egress._build_post_body(
            "osv.query",
            {"ecosystem": "PyPI", "name": "requests", "version": "2.0.0"},
        )
        doc = json.loads(body)
        self.assertEqual(doc["package"], {"ecosystem": "PyPI", "name": "requests"})
        self.assertEqual(doc["version"], "2.0.0")

    def test_osv_body_without_version(self):
        body = egress._build_post_body(
            "osv.query", {"ecosystem": "npm", "name": "lodash"}
        )
        doc = json.loads(body)
        self.assertEqual(doc["package"], {"ecosystem": "npm", "name": "lodash"})
        self.assertNotIn("version", doc)

    def test_unknown_post_endpoint_has_no_body_builder(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress._build_post_body("m8ven.score", {"url": "x"})


class ExecuteOutboundGateOrderTests(unittest.TestCase):
    """While the gate is closed, no outbound request (GET or POST) reaches the network."""

    def setUp(self):
        gate.close_gate()

    def tearDown(self):
        gate.close_gate()

    def test_execute_get_blocked_by_closed_gate(self):
        req = egress.build_outbound_request("github_repo_metadata", "acme/tool")
        with self.assertRaises(gate.GateClosedError):
            egress.execute_outbound(req)

    def test_execute_post_blocked_by_closed_gate(self):
        req = egress.build_outbound_request("osv_vulnerabilities", "PyPI:requests:2.0.0")
        with self.assertRaises(gate.GateClosedError):
            egress.execute_outbound(req)


class ExecuteOutboundDispatchTests(unittest.TestCase):
    """Verify GET dispatches to fetch_url and POST builds the right body — no network."""

    def setUp(self):
        gate.open_gate(consent_by="test")

    def tearDown(self):
        gate.close_gate()

    def test_get_dispatches_to_fetch_url_with_resolved_params(self):
        req = egress.build_outbound_request("github_repo_metadata", "acme/tool")
        stub = egress.HttpResult(
            url="https://api.github.com/repos/acme/tool",
            status=200, headers={}, body=b"{}", redirects=0,
        )
        with mock.patch.object(egress, "fetch_url", return_value=stub) as mocked:
            result = egress.execute_outbound(req)
        mocked.assert_called_once()
        call = mocked.call_args
        self.assertEqual(call.args[0], "github.repo")
        self.assertEqual(call.kwargs["owner"], "acme")
        self.assertEqual(call.kwargs["repo"], "tool")
        self.assertIs(result, stub)

    def test_post_sends_correct_body_url_and_method(self):
        req = egress.build_outbound_request("osv_vulnerabilities", "PyPI:requests:2.0.0")

        fake_response = mock.MagicMock()
        fake_response.__enter__.return_value = fake_response
        fake_response.__exit__.return_value = None
        fake_response.geturl.return_value = "https://api.osv.dev/v1/query"
        fake_response.status = 200
        fake_response.headers = {"Content-Type": "application/json"}
        fake_response.read.return_value = b'{"vulns":[]}'

        fake_opener = mock.MagicMock()
        fake_opener.open.return_value = fake_response

        with mock.patch.object(egress.urllib.request, "build_opener", return_value=fake_opener):
            result = egress.execute_outbound(req)

        self.assertEqual(result.status, 200)
        self.assertEqual(result.url, "https://api.osv.dev/v1/query")
        fake_opener.open.assert_called_once()
        sent_request = fake_opener.open.call_args.args[0]
        self.assertEqual(sent_request.full_url, "https://api.osv.dev/v1/query")
        self.assertEqual(sent_request.get_method(), "POST")
        doc = json.loads(sent_request.data)
        self.assertEqual(doc["package"], {"ecosystem": "PyPI", "name": "requests"})
        self.assertEqual(doc["version"], "2.0.0")


if __name__ == "__main__":
    unittest.main()
