import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "mirror-issues-to-hex-next.yml"


class MirrorIssuesWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_triggers_on_opened_issues_and_manual_dispatch(self):
        self.assertIn("issues:\n    types: [opened]", self.text)
        self.assertIn("workflow_dispatch:", self.text)
        self.assertIn("PERSONAL_ACCESS_TOKEN", self.text)
        self.assertIn("TARGET_REPO: Bingblop/Hex-Next", self.text)

    def test_never_interpolates_untrusted_issue_fields_in_shell(self):
        # Untrusted issue title/body/author must be read from GITHUB_EVENT_PATH,
        # never interpolated via ${{ github.event.issue.title/body/user }} in run:.
        for forbidden in (
            "github.event.issue.title",
            "github.event.issue.body",
            "github.event.issue.user",
            "github.event.issue.html_url",
        ):
            self.assertNotIn(forbidden, self.text)

    def test_deduplicates_with_marker_and_uses_least_privilege(self):
        self.assertIn("website-issue:", self.text)
        self.assertIn("/search/issues?q=", self.text)
        self.assertRegex(self.text, r"permissions:\s*\n\s*contents: read\s*\n\s*issues: read")
        # Public website issues must never receive comments linking the private repo.
        self.assertNotIn("/comments", self.text)


if __name__ == "__main__":
    unittest.main()
