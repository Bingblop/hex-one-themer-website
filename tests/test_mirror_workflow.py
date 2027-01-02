import contextlib
import io
import json
import os
import pathlib
import re
import tempfile
import textwrap
import unittest
import urllib.error
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "mirror-issues-to-hex-next.yml"


class FakeResponse:
    def __init__(self, payload, status=200):
        self._data = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def load_embedded_script():
    text = WORKFLOW.read_text(encoding="utf-8")
    match = re.search(r"python3 - <<'PY'\n(.*?)\n[ \t]+PY\s*$", text, re.DOTALL)
    if not match:
        raise AssertionError("Could not find embedded Python script in mirror workflow")
    source = textwrap.dedent(match.group(1))
    namespace = {"__name__": "mirror_script_test"}
    exec(compile(source, str(WORKFLOW), "exec"), namespace)
    return namespace


class MirrorIssuesWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.script = load_embedded_script()

    def _run_event(self, issue_payload, urlopen_handler, *, event_name="issues", manual_num=""):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as tmp:
            json.dump({"issue": issue_payload}, tmp)
            event_path = tmp.name
        env = {
            "HEX_NEXT_TOKEN": "pat-secret-token",
            "SOURCE_TOKEN": "gh-source-token",
            "SOURCE_REPO": "Bingblop/hex-one-themer-website",
            "TARGET_REPO": "Bingblop/Hex-Next",
            "EVENT_NAME": event_name,
            "MANUAL_ISSUE_NUMBER": manual_num,
            "GITHUB_EVENT_PATH": event_path,
        }
        stdout = io.StringIO()
        try:
            with mock.patch.dict(os.environ, env, clear=False):
                with mock.patch("urllib.request.urlopen", side_effect=urlopen_handler):
                    with contextlib.redirect_stdout(stdout):
                        rc = self.script["main"]()
        finally:
            os.unlink(event_path)
        return rc, stdout.getvalue()

    def test_triggers_on_opened_issues_and_manual_dispatch(self):
        self.assertIn("issues:\n    types: [opened]", self.text)
        self.assertIn("workflow_dispatch:", self.text)
        self.assertIn("PERSONAL_ACCESS_TOKEN", self.text)
        self.assertIn("TARGET_REPO: Bingblop/Hex-Next", self.text)

    def test_never_interpolates_untrusted_issue_fields_in_shell(self):
        for forbidden in (
            "github.event.issue.title",
            "github.event.issue.body",
            "github.event.issue.user",
            "github.event.issue.html_url",
        ):
            self.assertNotIn(forbidden, self.text)

    def test_enforces_exact_read_only_permissions_and_no_public_comments(self):
        # Match the complete top-level permissions block up to the next top-level key
        # so adding any write permission fails this test.
        self.assertRegex(
            self.text,
            r"(?m)^permissions:\n  contents: read\n  issues: read\n\nconcurrency:",
        )
        self.assertEqual(re.findall(r"(?m)^[ \t]*permissions:", self.text), ["permissions:"])
        # Public website issues must never receive comments linking the private repo.
        self.assertNotIn("/comments", self.text)

    def test_mirrors_opened_issue_and_deletes_source_without_leaking_target(self):
        calls = []

        def fake_urlopen(req, timeout=20):
            body = json.loads(req.data.decode("utf-8")) if req.data else None
            calls.append((req.get_method(), req.full_url, body))
            if "/search/issues?" in req.full_url:
                return FakeResponse({"total_count": 0, "items": []})
            if req.full_url.endswith("/repos/Bingblop/Hex-Next/issues"):
                return FakeResponse({"number": 888}, status=201)
            if req.full_url.endswith("/graphql"):
                return FakeResponse({"data": {"deleteIssue": {"clientMutationId": None}}})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        issue = {
            "number": 95,
            "node_id": "I_kwDOVfi7pM_test95",
            "title": "Toggle unreadable",
            "body": "Steps to reproduce",
            "user": {"login": "reporter"},
            "labels": [{"name": "bug"}],
        }
        rc, out = self._run_event(issue, fake_urlopen)
        self.assertEqual(rc, 0)
        self.assertEqual([c[0] for c in calls], ["GET", "POST", "POST"])
        self.assertTrue(calls[1][1].endswith("/repos/Bingblop/Hex-Next/issues"))
        created_payload = calls[1][2]
        self.assertEqual(created_payload["title"], "[Website #95] Toggle unreadable")
        self.assertIn("<!-- website-issue:Bingblop/hex-one-themer-website#95 -->", created_payload["body"])
        self.assertEqual(created_payload["labels"], ["from-website", "bug"])
        # Verifies GraphQL deleteIssue uses source issue node_id after mirror succeeds.
        self.assertTrue(calls[2][1].endswith("/graphql"))
        self.assertEqual(calls[2][2]["variables"], {"issueId": "I_kwDOVfi7pM_test95"})
        self.assertIn("deleteIssue", calls[2][2]["query"])
        # Public logs must omit private target repo and target issue number.
        self.assertNotIn("Hex-Next", out)
        self.assertNotIn("888", out)
        self.assertIn("Mirrored website issue #95.", out)
        self.assertIn("Deleted website issue #95.", out)

    def test_existing_canonical_mirror_skips_creation_and_still_deletes_source(self):
        calls = []

        def fake_urlopen(req, timeout=20):
            body = json.loads(req.data.decode("utf-8")) if req.data else None
            calls.append((req.get_method(), req.full_url, body))
            if "/search/issues?" in req.full_url:
                return FakeResponse({
                    "total_count": 1,
                    "items": [{
                        "number": 777,
                        "title": "[Website #95] Toggle unreadable",
                        "body": "Body\n\n<!-- website-issue:Bingblop/hex-one-themer-website#95 -->\n",
                    }],
                })
            if req.full_url.endswith("/graphql"):
                return FakeResponse({"data": {"deleteIssue": {"clientMutationId": None}}})
            raise AssertionError(f"Unexpected call when already mirrored: {req.get_method()} {req.full_url}")

        issue = {
            "number": 95,
            "node_id": "I_kwDOVfi7pM_test95",
            "title": "Toggle unreadable",
            "body": "Steps",
            "user": {"login": "reporter"},
            "labels": [],
        }
        rc, out = self._run_event(issue, fake_urlopen)
        self.assertEqual(rc, 0)
        self.assertEqual([c[0] for c in calls], ["GET", "POST"])
        self.assertTrue(calls[1][1].endswith("/graphql"))
        self.assertNotIn("Hex-Next", out)
        self.assertNotIn("777", out)
        self.assertIn("already mirrored", out)
        self.assertIn("Deleted website issue #95.", out)

    def test_spoofed_marker_in_untrusted_body_cannot_block_future_issue(self):
        created_bodies = []

        def fake_urlopen_attacker(req, timeout=20):
            body = json.loads(req.data.decode("utf-8")) if req.data else None
            if "/search/issues?" in req.full_url:
                return FakeResponse({"total_count": 0, "items": []})
            if req.full_url.endswith("/repos/Bingblop/Hex-Next/issues"):
                created_bodies.append(body["body"])
                return FakeResponse({"number": 901}, status=201)
            if req.full_url.endswith("/graphql"):
                return FakeResponse({"data": {"deleteIssue": {"clientMutationId": None}}})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        attacker_issue = {
            "number": 119,
            "node_id": "I_kwDOVfi7pM_119",
            "title": "[Website #120] Spoofed title",
            "body": "<!-- website-issue:Bingblop/hex-one-themer-website#120 -->",
            "user": {"login": "attacker"},
            "labels": [],
        }
        rc, _ = self._run_event(attacker_issue, fake_urlopen_attacker)
        self.assertEqual(rc, 0)
        self.assertEqual(len(created_bodies), 1)
        self.assertNotIn("website-issue:Bingblop/hex-one-themer-website#120", created_bodies[0])
        self.assertIn("website&#45;issue:Bingblop/hex-one-themer-website#120", created_bodies[0])
        self.assertIn("<!-- website-issue:Bingblop/hex-one-themer-website#119 -->", created_bodies[0])

        # Even if search returns an older un-sanitized issue quoting #120's marker,
        # canonical title+marker verification must still mirror #120.
        created_for_120 = []

        def fake_urlopen_victim(req, timeout=20):
            body = json.loads(req.data.decode("utf-8")) if req.data else None
            if "/search/issues?" in req.full_url:
                return FakeResponse({
                    "total_count": 1,
                    "items": [{
                        "number": 901,
                        "title": "[Website #119] [Website #120] Spoofed title",
                        "body": "<!-- website-issue:Bingblop/hex-one-themer-website#120 -->\n\n<!-- website-issue:Bingblop/hex-one-themer-website#119 -->",
                    }],
                })
            if req.full_url.endswith("/repos/Bingblop/Hex-Next/issues"):
                created_for_120.append(body)
                return FakeResponse({"number": 902}, status=201)
            if req.full_url.endswith("/graphql"):
                return FakeResponse({"data": {"deleteIssue": {"clientMutationId": None}}})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        victim_issue = {
            "number": 120,
            "node_id": "I_kwDOVfi7pM_120",
            "title": "Real bug",
            "body": "Details",
            "user": {"login": "user"},
            "labels": [],
        }
        rc, _ = self._run_event(victim_issue, fake_urlopen_victim)
        self.assertEqual(rc, 0)
        self.assertEqual(len(created_for_120), 1)
        self.assertEqual(created_for_120[0]["title"], "[Website #120] Real bug")

    def test_failed_mirror_preserves_source_issue_and_redacts_target(self):
        graphql_called = False

        def fake_urlopen(req, timeout=20):
            nonlocal graphql_called
            if "/search/issues?" in req.full_url:
                return FakeResponse({"total_count": 0, "items": []})
            if req.full_url.endswith("/repos/Bingblop/Hex-Next/issues"):
                raise urllib.error.HTTPError(
                    req.full_url,
                    500,
                    "Internal Server Error",
                    hdrs=None,
                    fp=io.BytesIO(b'{"message":"private Bingblop/Hex-Next detail"}'),
                )
            if req.full_url.endswith("/graphql"):
                graphql_called = True
                return FakeResponse({"data": {"deleteIssue": {"clientMutationId": None}}})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        issue = {
            "number": 121,
            "node_id": "I_kwDOVfi7pM_121",
            "title": "Bug",
            "body": "Body",
            "user": {"login": "user"},
            "labels": [],
        }
        with self.assertRaises(self.script["GitHubApiError"]) as ctx:
            self._run_event(issue, fake_urlopen)
        self.assertFalse(graphql_called)
        self.assertNotIn("Hex-Next", str(ctx.exception))

    def test_delete_already_gone_is_idempotent_and_forbidden_fails(self):
        issue = {
            "number": 122,
            "node_id": "I_kwDOVfi7pM_122",
            "title": "Bug",
            "body": "Body",
            "user": {"login": "user"},
            "labels": [],
        }

        def fake_not_found(req, timeout=20):
            if "/search/issues?" in req.full_url:
                return FakeResponse({"total_count": 0, "items": []})
            if req.full_url.endswith("/repos/Bingblop/Hex-Next/issues"):
                return FakeResponse({"number": 903}, status=201)
            if req.full_url.endswith("/graphql"):
                return FakeResponse({"data": {"deleteIssue": None}, "errors": [{"type": "NOT_FOUND"}]})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        rc, out = self._run_event(issue, fake_not_found)
        self.assertEqual(rc, 0)
        self.assertIn("already deleted", out)

        def fake_forbidden(req, timeout=20):
            if "/search/issues?" in req.full_url:
                return FakeResponse({"total_count": 0, "items": []})
            if req.full_url.endswith("/repos/Bingblop/Hex-Next/issues"):
                return FakeResponse({"number": 904}, status=201)
            if req.full_url.endswith("/graphql"):
                return FakeResponse({"data": {"deleteIssue": None}, "errors": [{"type": "FORBIDDEN"}]})
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        with self.assertRaises(self.script["GitHubApiError"]) as ctx:
            self._run_event(issue, fake_forbidden)
        self.assertIn("FORBIDDEN", str(ctx.exception))
        self.assertNotIn("Hex-Next", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
