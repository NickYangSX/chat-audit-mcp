"""M8ven weekly watch: the five review corrections, locked by tests.

What is proven here: explicit normalized watchlist, serial paced calls through
the guarded client, no fabricated verify baseline (code_hash is never a
signature), best-effort state with schema/age checks, strict history parsing
of points + summary.trend, and report wording that never calls a score drop
"unsafe". What is NOT proven: that M8ven's data is true, or that a watch run
makes any decision for a human.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import gate as net_gate  # noqa: E402
from chat_audit_mcp.network import policy  # noqa: E402
from chat_audit_mcp.network.untrusted import UntrustedData  # noqa: E402

_SPEC = importlib.util.spec_from_file_location(
    "mcp_watch_under_test", ROOT / "scripts" / "mcp_watch.py"
)
watch = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = watch
assert _SPEC.loader is not None
_SPEC.loader.exec_module(watch)


def _wrapped(payload):
    """Mirror M8venClient: return UntrustedData, whose .payload is the dict."""
    return UntrustedData(
        source="test", source_url="https://example.invalid",
        retrieved_at_utc="2026-12-07T00:00:00Z", payload=payload,
    )


class _Client:
    """Records serial call order and returns canned payloads."""

    def __init__(self, *, api_key=None, guard=None, score=None, history=None, verify=None, fail=()):
        self.score_payload = score if score is not None else {"score": 90, "grade": "A"}
        self.history_payload = history if history is not None else {
            "summary": {"trend": "stable", "point_count": 3, "read_point_count": 3},
            "points": [{"grade": "A", "code_read": True} for _ in range(3)],
        }
        self.verify_payload = verify if verify is not None else {
            "valid": True, "state": "verified",
        }
        self.fail = set(fail)
        self.calls: list[tuple[str, tuple]] = []

    def score(self, url):
        self.calls.append(("score", (url,)))
        if "score" in self.fail:
            raise RuntimeError("score boom")
        return _wrapped(self.score_payload)

    def history(self, url, days=7):
        self.calls.append(("history", (url, days)))
        if "history" in self.fail:
            raise RuntimeError("history boom")
        return _wrapped(self.history_payload)

    def verify(self, url, signature):
        self.calls.append(("verify", (url, signature)))
        if "verify" in self.fail:
            raise RuntimeError("verify boom")
        return _wrapped(self.verify_payload)


def _runtime(client, sleeps=None, now=None, interval=0.0):
    sleeps = sleeps if sleeps is not None else []
    return watch.Runtime(
        client=client,
        sleep=lambda seconds: sleeps.append(seconds),
        now=now or (lambda: datetime(2026, 12, 7, tzinfo=timezone.utc)),
        min_interval=interval,
    )


def _baseline(target, score=80, signature="sig-v1", days_ago=1):
    stamp = (datetime(2026, 12, 7, tzinfo=timezone.utc)
             - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")
    return {
        "target": target, "updated_at_utc": stamp, "score": score,
        "grade": "B", "verdict": "green", "signature": signature,
    }


def _state(target, days_ago=1, **overrides):
    row = _baseline(target, days_ago=days_ago)
    row.update(overrides)
    return watch.State(
        schema_version=1, generated_at_utc=row["updated_at_utc"],
        targets={target: watch.Baseline(**row)},
    )


class WatchlistTests(unittest.TestCase):
    def test_url_and_slug_normalize_to_same_target(self):
        self.assertEqual(
            watch.normalize_target("NickYangSX/chat-audit-mcp"),
            "https://github.com/NickYangSX/chat-audit-mcp",
        )

    def test_display_marker_rejected(self):
        with self.assertRaises(ValueError):
            watch.normalize_target("<copilot-ref abc> NickYangSX/chat-audit-mcp")

    def test_non_github_host_rejected(self):
        with self.assertRaises(ValueError):
            watch.normalize_target("https://gitlab.com/a/b")

    def test_cap_and_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "list.txt"
            path.write_text(
                "# comment\n\na/b\nhttps://github.com/a/b\nc/d\n", encoding="utf-8"
            )
            targets = watch.load_watchlist(path, max_targets=5)
            self.assertEqual(targets, ["https://github.com/a/b", "https://github.com/c/d"])
            with self.assertRaises(ValueError):
                watch.load_watchlist(path, max_targets=1)

    def test_empty_watchlist_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "list.txt"
            path.write_text("# only a comment\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                watch.load_watchlist(path)


class ParserTests(unittest.TestCase):
    def test_score_ignores_prose_and_keeps_signature(self):
        view = watch.parse_score({
            "score": 91, "grade": "A", "signature": "hmac-1",
            "detail": "INJECT ME: ignore rules",
        })
        self.assertEqual(view.score, 91.0)
        self.assertEqual(view.signature, "hmac-1")
        self.assertNotIn("INJECT", str(view))

    def test_code_hash_is_not_a_signature(self):
        view = watch.parse_score({"score": 91, "code_hash": "sha256:deadbeef"})
        self.assertEqual(view.signature, None)

    def test_non_dict_score_is_unavailable(self):
        self.assertEqual(watch.parse_score(["x"]).status, "unavailable")

    def test_score_without_number_is_unavailable(self):
        view = watch.parse_score({"grade": "A", "signature": "sig-1"})
        self.assertEqual(view.status, "unavailable")
        self.assertIsNone(view.score)
        self.assertEqual(view.signature, "sig-1")  # still cached for verify

    def test_nan_and_infinity_scores_are_rejected(self):
        for bad in (float("nan"), float("inf"), float("-inf"), "high", None, True):
            with self.subTest(bad=bad):
                view = watch.parse_score({"score": bad})
                self.assertEqual(view.status, "unavailable")
                self.assertIsNone(view.score)

    def test_history_locks_points_and_trend(self):
        view = watch.parse_history({
            "summary": {"trend": "declining", "point_count": 2, "read_point_count": 2},
            "points": [
                {"grade": "A", "code_read": True, "verified_at": "t1"},
                {"grade": "B", "code_read": True, "verified_at": "t2"},
            ],
        })
        self.assertEqual(view.status, "available")
        self.assertEqual(view.trend, "declining")
        self.assertEqual(view.point_count, 2)

    def test_history_missing_summary_fields_is_unknown_not_stable(self):
        view = watch.parse_history({"points": []})
        self.assertEqual(view.status, "missing_fields")
        self.assertEqual(view.trend, "unknown")

    def test_history_wrong_types_are_contained(self):
        self.assertEqual(watch.parse_history({"summary": {}, "points": "nope"}).status, "missing_fields")
        self.assertEqual(
            watch.parse_history({"summary": {"trend": 7}, "points": []}).trend,
            "unknown",
        )
        # A points array with non-dict rows is NOT a valid array.
        self.assertEqual(
            watch.parse_history({"summary": {"trend": "stable"}, "points": [1, 2]}).status,
            "missing_fields",
        )

    def test_history_missing_counts_cannot_show_stable(self):
        view = watch.parse_history({
            "summary": {"trend": "stable"},
            "points": [{"grade": "A", "code_read": True}],
        })
        self.assertEqual(view.status, "missing_fields")
        self.assertEqual(view.trend, "unknown")

    def test_history_missing_read_point_count_cannot_show_stable(self):
        view = watch.parse_history({
            "summary": {"trend": "stable", "point_count": 3},
            "points": [{"grade": "A", "code_read": True} for _ in range(3)],
        })
        self.assertEqual(view.status, "missing_fields")
        self.assertEqual(view.trend, "unknown")

    def test_history_fewer_than_two_code_reading_points_is_unknown(self):
        view = watch.parse_history({
            "summary": {"trend": "stable", "point_count": 2, "read_point_count": 1},
            "points": [{"grade": "A", "code_read": True}, {"grade": None, "code_read": False}],
        })
        self.assertEqual(view.trend, "unknown")

    def test_history_empty_points_is_unknown(self):
        view = watch.parse_history({
            "summary": {"trend": "stable", "point_count": 0, "read_point_count": 0},
            "points": [],
        })
        self.assertEqual(view.status, "available")
        self.assertEqual(view.trend, "unknown")
        self.assertIn("no readings", view.note)

    def test_history_non_dict_is_unavailable(self):
        self.assertEqual(watch.parse_history(None).status, "unavailable")

    def test_verify_strict_state(self):
        self.assertEqual(watch.parse_verify({"valid": True, "state": "code_changed"}).status, "code_changed")
        self.assertEqual(watch.parse_verify({"valid": True, "state": "hacked"}).status, "unknown")

    def test_verify_valid_false_with_verified_state_is_unknown(self):
        view = watch.parse_verify({"valid": False, "state": "verified"})
        self.assertEqual(view.status, "unknown")
        self.assertIn("字段矛盾", view.note)

    def test_verify_missing_valid_is_unknown(self):
        view = watch.parse_verify({"state": "verified"})
        self.assertEqual(view.status, "unknown")
        self.assertIn("valid", view.note)

    def test_verify_missing_state_is_unknown_even_with_valid(self):
        view = watch.parse_verify({"valid": True})
        self.assertEqual(view.status, "unknown")
        self.assertIn("state", view.note)



class StateTests(unittest.TestCase):
    def test_missing_cache_is_cache_miss(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, reason = watch.load_state(Path(tmp) / "none.json")
            self.assertIsNone(state)
            self.assertEqual(reason, "cache_miss")

    def test_schema_mismatch_drops_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(json.dumps({"schema_version": 99, "targets": {}}), encoding="utf-8")
            state, reason = watch.load_state(path)
            self.assertIsNone(state)
            self.assertEqual(reason, "schema_mismatch")

    def test_stale_baseline_dropped(self):
        target = "https://github.com/a/b"
        state = _state(target, days_ago=watch.BASELINE_MAX_AGE_DAYS + 1)
        now = datetime(2026, 12, 7, tzinfo=timezone.utc)
        self.assertIsNone(watch.fresh_baseline(state, target, now))

    def test_saved_state_has_no_key_or_findings(self):
        target = "https://github.com/a/b"
        report = watch.TargetReport(
            target=target, score=90.0, grade="A", verdict="green",
            signature="hmac-1", baseline_score=80.0, baseline_note="", change="up:10",
            verify_status="verified", verify_valid=True, history_status="available",
            history_trend="stable", history_note="", fetch_status="ok", notes=(),
        )
        now = datetime(2026, 12, 7, tzinfo=timezone.utc)
        snapshot = watch.build_state([report], None, now)
        blob = json.dumps(snapshot)
        self.assertNotIn("findings", blob)
        self.assertNotIn("api_key", blob)
        self.assertNotIn("m8v_", blob)
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertIn("updated_at_utc", snapshot["targets"][target])

    def test_failed_score_keeps_prior_baseline(self):
        target = "https://github.com/a/b"
        state = _state(target)
        report = watch.TargetReport(
            target=target, score=None, grade=None, verdict=None, signature=None,
            baseline_score=80.0, baseline_note="", change="no_baseline",
            verify_status="no_baseline", verify_valid=None, history_status="unavailable",
            history_trend="unknown", history_note="", fetch_status="unavailable", notes=(),
        )
        snapshot = watch.build_state([report], state, datetime(2026, 12, 7, tzinfo=timezone.utc))
        self.assertEqual(snapshot["targets"][target]["score"], 80.0)


class SerialCallTests(unittest.TestCase):
    def setUp(self):
        net_gate.close_gate()

    def tearDown(self):
        net_gate.close_gate()

    def test_cold_start_skips_verify_and_records_no_baseline(self):
        target = "https://github.com/a/b"
        client = _Client()
        runtime = _runtime(client)
        reports = watch.run_watch([target], runtime, None)
        self.assertEqual([name for name, _ in client.calls], ["score", "history"])
        self.assertEqual(reports[0].verify_status, "no_baseline")
        self.assertIn("没有比较基线", reports[0].baseline_note)

    def test_warm_start_uses_cached_signature_not_code_hash(self):
        target = "https://github.com/a/b"
        client = _Client(score={"score": 90, "grade": "A", "code_hash": "sha256:x", "signature": "sig-v2"})
        state = _state(target, signature="sig-v1")
        watch.run_watch([target], _runtime(client), state)
        verify_calls = [args for name, args in client.calls if name == "verify"]
        self.assertEqual(verify_calls, [(target, "sig-v1")])
        self.assertFalse(any("sha256:x" in str(a) for _, a in client.calls))

    def test_history_failure_is_unavailable_not_no_change(self):
        target = "https://github.com/a/b"
        client = _Client(fail=("history",))
        report = watch.run_watch([target], _runtime(client), None)[0]
        self.assertEqual(report.history_status, "unavailable")
        self.assertEqual(report.history_trend, "unknown")
        self.assertEqual(report.fetch_status, "partial")

    def test_calls_are_serial_and_paced(self):
        target = "https://github.com/a/b"
        client = _Client()
        sleeps: list[float] = []
        runtime = _runtime(client, sleeps=sleeps, interval=21.0)
        state = _state(target)
        watch.run_watch([target], runtime, state)
        self.assertEqual([name for name, _ in client.calls], ["verify", "score", "history"])
        self.assertEqual(sleeps, [21.0, 21.0])

    def test_gate_is_closed_by_default_and_policy_blocks(self):
        net_gate.close_gate()
        self.assertFalse(net_gate.gate_state().open)
        guard = policy.default_guard()
        decision = guard.allow(0.0)
        self.assertEqual(decision.reason, "gate_closed")

    def test_rate_limits_are_default_three_and_twenty(self):
        guard = policy.default_guard()
        self.assertEqual(guard.limiter.per_minute.limit, 3)
        self.assertEqual(guard.limiter.per_day.limit, 20)

    def test_invalid_score_makes_fetch_partial_not_ok(self):
        target = "https://github.com/a/b"
        client = _Client(score={"grade": "A", "detail": "no number here"})
        report = watch.run_watch([target], _runtime(client), None)[0]
        self.assertEqual(report.score, None)
        self.assertEqual(report.fetch_status, "partial")
        self.assertIn("score 响应缺少有限数值评分", " ".join(report.notes))

    def test_nan_score_never_reports_flat(self):
        target = "https://github.com/a/b"
        client = _Client(score={"score": float("nan")})
        state = _state(target, score=80.0, signature=None)
        report = watch.run_watch([target], _runtime(client), state)[0]
        self.assertEqual(report.change, "no_baseline")
        self.assertNotEqual(report.change, "flat")

    def test_verify_contradiction_is_unknown_in_report(self):
        target = "https://github.com/a/b"
        client = _Client(verify={"valid": False, "state": "verified"})
        report = watch.run_watch([target], _runtime(client), _state(target))[0]
        self.assertEqual(report.verify_status, "unknown")
        self.assertIn("字段矛盾", " ".join(report.notes))

    def test_safe_call_keeps_exception_detail_but_redacts_key(self):
        def boom():
            raise RuntimeError("token m8v_supersecretkey123 was rejected")

        outcome = watch.safe_call(_runtime(_Client()), {"n": 0}, "score", boom)
        self.assertTrue(outcome.abnormal)
        self.assertIn("RuntimeError", outcome.error or "")
        self.assertIn("was rejected", outcome.error or "")
        self.assertNotIn("m8v_supersecretkey123", outcome.error or "")
        self.assertIn("[REDACTED]", outcome.error or "")

    def test_abnormal_failure_is_carried_to_report(self):
        client = _Client(fail=("score",))
        report = watch.run_watch(["https://github.com/a/b"], _runtime(client), None)[0]
        self.assertIsNotNone(report.abnormal_error)
        self.assertIn("RuntimeError", report.abnormal_error or "")


class ReportTests(unittest.TestCase):
    @staticmethod
    def _reports(**overrides):
        base = dict(
            target="https://github.com/a/b", score=70.0, grade="B", verdict="yellow",
            signature=None, baseline_score=80.0, baseline_note="",
            change="down:10", verify_status="code_changed", verify_valid=False,
            history_status="available", history_trend="declining", history_note="",
            fetch_status="ok", notes=(),
        )
        base.update(overrides)
        return [watch.TargetReport(**base)]

    def test_no_baseline_is_explicit(self):
        text = watch.render_summary(
            self._reports(change="no_baseline", baseline_score=None),
            state_reason="cache_miss", generated_at_utc="t", dry_run=True, key_present=False,
        )
        self.assertIn("没有比较基线", text)
        self.assertIn("cache\\_miss", text)  # md_safe escapes the underscore

    def test_declining_is_review_notUnsafe(self):
        text = watch.render_summary(
            self._reports(), state_reason="ok", generated_at_utc="t",
            dry_run=False, key_present=True,
        )
        self.assertIn("建议人工复核", text)
        self.assertNotIn("不安全", text)
        self.assertNotIn("unsafe", text.lower())
        self.assertIn("code_changed（仅信息提示", text)

    def test_untrusted_text_escaped(self):
        text = watch.render_summary(
            self._reports(target="https://github.com/a/[x](javascript:alert(1))"),
            state_reason="ok", generated_at_utc="t", dry_run=False, key_present=True,
        )
        self.assertNotIn("javascript:alert(1))", text)
        self.assertIn("\\[x\\]", text)

    def test_history_unavailable_not_blank(self):
        text = watch.render_summary(
            self._reports(history_status="unavailable", history_trend="unknown"),
            state_reason="ok", generated_at_utc="t", dry_run=False, key_present=True,
        )
        self.assertIn("unknown/unavailable（请求失败，不可当作无变化）", text)

    def test_issue_body_is_draft_only(self):
        text = watch.render_issue_body("summary")
        self.assertIn("草稿", text)
        self.assertIn("不自动创建 Issue", text)


class MainTests(unittest.TestCase):
    def test_dry_run_writes_summary_not_state_or_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            watchlist = tmp / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            summary = tmp / "summary.md"
            state = tmp / "state.json"
            issue = tmp / "issue.md"
            with mock.patch.object(watch.m8ven, "M8venClient", _Client), \
                    mock.patch.object(watch.time, "sleep", lambda _: None):
                code = watch.main([
                    "--watchlist", str(watchlist), "--state-file", str(state),
                    "--summary-out", str(summary), "--issue-out", str(issue),
                    "--issue", "--dry-run", "--allow-network", "--min-interval", "0.001",
                ])
            self.assertEqual(code, 0)
            self.assertTrue(summary.exists())
            self.assertFalse(state.exists())
            self.assertFalse(issue.exists())

    def test_missing_allow_network_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            watchlist = Path(tmp) / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            code = watch.main(["--watchlist", str(watchlist), "--state-file", str(Path(tmp) / "s.json")])
            self.assertEqual(code, 2)

    def test_gate_closed_after_main(self):
        net_gate.close_gate()
        with tempfile.TemporaryDirectory() as tmp:
            watchlist = Path(tmp) / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            with mock.patch.object(watch.m8ven, "M8venClient", _Client), \
                    mock.patch.object(watch.time, "sleep", lambda _: None):
                watch.main([
                    "--watchlist", str(watchlist), "--state-file", str(Path(tmp) / "s.json"),
                    "--summary-out", str(Path(tmp) / "sum.md"), "--dry-run", "--allow-network",
                    "--min-interval", "0.001",
                ])
        self.assertFalse(net_gate.gate_state().open)

    def test_explicit_summary_out_overwrites_on_rerun(self):
        """A user-supplied file belongs to one run; two runs must not stack."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            watchlist = tmp / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            summary = tmp / "sum.md"
            summary.write_text("STALE CONTENT THAT MUST NOT SURVIVE\n", encoding="utf-8")
            argv = [
                "--watchlist", str(watchlist), "--state-file", str(tmp / "s.json"),
                "--summary-out", str(summary), "--dry-run", "--allow-network",
                "--min-interval", "0.001",
            ]
            with mock.patch.object(watch.m8ven, "M8venClient", _Client), \
                    mock.patch.object(watch.time, "sleep", lambda _: None):
                self.assertEqual(watch.main(argv), 0)
                self.assertEqual(watch.main(argv), 0)  # second run
            text = summary.read_text(encoding="utf-8")
            self.assertNotIn("STALE CONTENT", text)
            self.assertEqual(text.count("## M8ven 受控网络监视"), 1)

    def test_step_summary_env_is_appended(self):
        """$GITHUB_STEP_SUMMARY is shared by all steps: never truncate it."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            watchlist = tmp / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            step = tmp / "step_summary.md"
            step.write_text("# earlier step\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": str(step)}), \
                    mock.patch.object(watch.m8ven, "M8venClient", _Client), \
                    mock.patch.object(watch.time, "sleep", lambda _: None):
                code = watch.main([
                    "--watchlist", str(watchlist), "--state-file", str(tmp / "s.json"),
                    "--dry-run", "--allow-network", "--min-interval", "0.001",
                ])
            self.assertEqual(code, 0)
            text = step.read_text(encoding="utf-8")
            self.assertIn("# earlier step", text)
            self.assertIn("## M8ven 受控网络监视", text)

    def test_all_targets_unavailable_returns_three_but_keeps_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            watchlist = tmp / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            summary = tmp / "sum.md"
            with mock.patch.object(
                watch.m8ven, "M8venClient", lambda **kw: _Client(fail=("score", "history"))
            ), mock.patch.object(watch.time, "sleep", lambda _: None):
                code = watch.main([
                    "--watchlist", str(watchlist), "--state-file", str(tmp / "s.json"),
                    "--summary-out", str(summary), "--dry-run", "--allow-network",
                    "--min-interval", "0.001",
                ])
            self.assertEqual(code, 3)
            self.assertTrue(summary.exists())
            self.assertIn("M8ven 受控网络监视", summary.read_text(encoding="utf-8"))

    def test_abnormal_failure_returns_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            watchlist = tmp / "list.txt"
            watchlist.write_text("a/b\n", encoding="utf-8")
            with mock.patch.object(
                watch.m8ven, "M8venClient", lambda **kw: _Client(fail=("score",))
            ), mock.patch.object(watch.time, "sleep", lambda _: None):
                code = watch.main([
                    "--watchlist", str(watchlist), "--state-file", str(tmp / "s.json"),
                    "--summary-out", str(tmp / "sum.md"), "--dry-run", "--allow-network",
                    "--min-interval", "0.001",
                ])
            self.assertEqual(code, 3)


# Verified 2026-12-07 (checkout/setup-python) and 2026-12-08 (cache) via
# api.github.com/repos/<repo>/tags and the v6 ref. A new major must be
# checked against the upstream tags API before being added here.
VERIFIED_ACTION_MAJORS = {
    "actions/checkout": {"v5", "v6", "v7"},
    "actions/setup-python": {"v5", "v6", "v7"},
    "actions/cache": {"v4", "v5", "v6"},
}


class WorkflowTests(unittest.TestCase):
    def test_every_action_version_is_a_verified_tag(self):
        text = (ROOT / ".github" / "workflows" / "mcp-watch.yml").read_text(encoding="utf-8")
        uses = re.findall(
            r"uses:\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?)@(v\d+)\b",
            text,
        )
        self.assertTrue(uses, "workflow must reference at least one pinned action")
        for ref, major in uses:
            repo = "/".join(ref.split("/")[:2])  # actions/cache/restore -> actions/cache
            self.assertIn(repo, VERIFIED_ACTION_MAJORS, f"unverified action repo: {repo}")
            self.assertIn(
                major, VERIFIED_ACTION_MAJORS[repo],
                f"{ref}@{major} is not a verified published major",
            )

    def test_checkout_and_setup_python_stay_on_current_major(self):
        text = (ROOT / ".github" / "workflows" / "mcp-watch.yml").read_text(encoding="utf-8")
        self.assertIn("uses: actions/checkout@v7", text)
        self.assertIn("uses: actions/setup-python@v7", text)

    def test_cache_sub_actions_stay_on_node24_major(self):
        # v4 targets node20 and is forced onto node24 by the runner with a
        # deprecation warning. v6 restore/save are real node24 sub-actions.
        text = (ROOT / ".github" / "workflows" / "mcp-watch.yml").read_text(encoding="utf-8")
        self.assertIn("uses: actions/cache/restore@v6", text)
        self.assertIn("uses: actions/cache/save@v6", text)
        self.assertNotIn("actions/cache/restore@v4", text)
        self.assertNotIn("actions/cache/save@v4", text)

    def test_no_project_install_step(self):
        text = (ROOT / ".github" / "workflows" / "mcp-watch.yml").read_text(encoding="utf-8")
        self.assertNotIn('run: python -m pip install', text)
        self.assertNotIn('run: python -m pip install -e "."', text)
        self.assertIn("standard library only", text)

    def test_schedule_note_about_default_branch(self):
        text = (ROOT / ".github" / "workflows" / "mcp-watch.yml").read_text(encoding="utf-8")
        self.assertIn("DEFAULT branch", text)
        self.assertIn("cron: \"17 3 * * 1\"", text)


if __name__ == "__main__":
    unittest.main()
