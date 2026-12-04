"""Egress allowlist tests: template substitution, redirect guard, gate order."""

import sys
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import egress, gate  # noqa: E402


class BuildUrlTests(unittest.TestCase):
    def test_score_endpoint_substitutes_encoded_value(self):
        url = egress.build_url(
            "m8ven.score", url="https://github.com/a/b?x=1&y=2"
        )
        parsed = urllib.parse.urlparse(url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "m8ven.ai")
        self.assertEqual(parsed.path, "/api/mcp/score")
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(query["url"], ["https://github.com/a/b?x=1&y=2"])

    def test_history_endpoint_accepts_days(self):
        url = egress.build_url("m8ven.history", url="https://github.com/a/b", days="30")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(query["days"], ["30"])
        self.assertEqual(query["url"], ["https://github.com/a/b"])

    def test_unknown_endpoint_key_blocked(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_url("evil.example", url="x")
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")

    def test_unknown_parameter_blocked(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_url("m8ven.score", url="x", sneaky="payload")
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")
        self.assertIn("sneaky", str(ctx.exception))

    def test_missing_required_parameter_blocked(self):
        with self.assertRaises(egress.EgressBlockedError):
            egress.build_url("m8ven.score")

    def test_value_cannot_smuggle_extra_query_fields(self):
        # URL-encoding must keep & and = from becoming new query fields.
        url = egress.build_url(
            "m8ven.score", url="https://x.com/a&evil=1&=2"
        )
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(set(query), {"url"})
        self.assertEqual(query["url"], ["https://x.com/a&evil=1&=2"])

    def test_allowlist_is_hardcoded_https_only(self):
        expected_hosts = {"m8ven.ai", "api.github.com", "api.osv.dev"}
        self.assertTrue(egress.ALLOWED_ENDPOINTS)
        for template in egress.ALLOWED_ENDPOINTS.values():
            parsed = urllib.parse.urlparse(template.url_template)
            self.assertEqual(parsed.scheme, "https", f"{template.key} not https")
            self.assertIn(
                parsed.netloc, expected_hosts,
                f"{template.key} host {parsed.netloc} not allowlisted",
            )

    def test_github_repo_endpoint_substitutes_owner_and_repo(self):
        url = egress.build_url("github.repo", owner="acme", repo="tool")
        parsed = urllib.parse.urlparse(url)
        self.assertEqual(parsed.netloc, "api.github.com")
        self.assertEqual(parsed.path, "/repos/acme/tool")
        self.assertEqual(parsed.query, "")

    def test_github_repo_owner_cannot_smuggle_path_segments(self):
        # URL-encoding keeps "/" from creating extra path segments.
        url = egress.build_url("github.repo", owner="acme/evil", repo="tool")
        parsed = urllib.parse.urlparse(url)
        self.assertEqual(parsed.path, "/repos/acme%2Fevil/tool")

    def test_osv_query_returns_fixed_url_and_validates_param_names(self):
        # POST endpoint: URL is fixed; only the parameter *names* are checked.
        url = egress.build_url(
            "osv.query", ecosystem="PyPI", name="requests", version="2.0.0"
        )
        self.assertEqual(url, "https://api.osv.dev/v1/query")

    def test_osv_query_rejects_unknown_param(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            egress.build_url(
                "osv.query", ecosystem="PyPI", name="requests", sneaky="payload"
            )
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")
        self.assertIn("sneaky", str(ctx.exception))


class RedirectGuardTests(unittest.TestCase):
    def setUp(self):
        allowed = frozenset(
            urllib.parse.urlparse(template.url_template).netloc
            for template in egress.ALLOWED_ENDPOINTS.values()
        )
        self.handler = egress._GuardedRedirectHandler(allowed)
        self.request = urllib.request.Request(
            "https://m8ven.ai/api/mcp/score?url=x"
        )

    def test_same_host_redirect_allowed(self):
        self.handler.redirect_request(
            self.request, None, 302, "Found", {}, "https://m8ven.ai/elsewhere"
        )
        self.assertEqual(self.handler.redirect_count, 1)

    def test_cross_host_redirect_blocked(self):
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            self.handler.redirect_request(
                self.request, None, 302, "Found", {},
                "https://evil.example.com/x",
            )
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")
        self.assertIn("evil.example.com", str(ctx.exception))

    def test_non_https_redirect_blocked(self):
        with self.assertRaises(egress.EgressBlockedError):
            self.handler.redirect_request(
                self.request, None, 302, "Found", {}, "http://m8ven.ai/x"
            )

    def test_too_many_redirects_blocked(self):
        for _ in range(egress._MAX_REDIRECTS):
            self.handler.redirect_request(
                self.request, None, 302, "Found", {}, "https://m8ven.ai/next"
            )
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            self.handler.redirect_request(
                self.request, None, 302, "Found", {}, "https://m8ven.ai/next"
            )
        self.assertIn("too many redirects", str(ctx.exception))

    def test_post_redirect_blocked(self):
        # 301/302 silently downgrade POST->GET and drop the body; 307/308 keep
        # it but inconsistently across Python versions. Refuse outright so a
        # POST can never silently lose its body on a redirect.
        post_req = urllib.request.Request(
            "https://api.osv.dev/v1/query", method="POST"
        )
        with self.assertRaises(egress.EgressBlockedError) as ctx:
            self.handler.redirect_request(
                post_req, None, 307, "Temporary Redirect", {},
                "https://api.osv.dev/v1/query",
            )
        self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")
        self.assertIn("POST", str(ctx.exception))


class FetchUrlGateOrderTests(unittest.TestCase):
    """While the gate is closed, nothing may reach the network layer."""

    def setUp(self):
        gate.close_gate()

    def tearDown(self):
        gate.close_gate()

    def test_fetch_blocked_by_closed_gate(self):
        with self.assertRaises(gate.GateClosedError) as ctx:
            egress.fetch_url("m8ven.score", url="https://github.com/x/y")
        self.assertEqual(ctx.exception.code, "NETWORK_GATE_CLOSED")

    def test_fetch_rejects_post_endpoint(self):
        # POST endpoints must not be executed by fetch_url (GET-only). The
        # check fires after the gate is open, proving the rejection is from
        # the egress layer, not from the closed gate.
        gate.open_gate(consent_by="test")
        try:
            with self.assertRaises(egress.EgressBlockedError) as ctx:
                egress.fetch_url(
                    "osv.query", ecosystem="PyPI", name="requests", version="2.0.0"
                )
            self.assertEqual(ctx.exception.code, "EGRESS_BLOCKED")
            self.assertIn("method=POST", str(ctx.exception))
        finally:
            gate.close_gate()


if __name__ == "__main__":
    unittest.main()
