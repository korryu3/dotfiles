import json
import subprocess
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard-pr-posting.sh"


def decision(command):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    result = subprocess.run(
        ["bash", str(HOOK)], input=json.dumps(payload), capture_output=True, text=True
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"]


class TestGuardPrPosting(unittest.TestCase):
    # 自分のPRかどうかに関わらず、書き込みは確認を求める

    def test_asks_for_pr_comment(self):
        self.assertEqual(decision('gh pr comment 123 --body "x"'), "ask")

    def test_asks_for_pr_comment_on_current_branch(self):
        self.assertEqual(decision('gh pr comment --body "x"'), "ask")

    def test_asks_for_pr_review(self):
        self.assertEqual(decision('gh pr review 123 --comment -b "x"'), "ask")

    def test_asks_for_review_comment_reply(self):
        self.assertEqual(
            decision('gh api repos/o/r/pulls/1/comments/2/replies --method POST -f body="x"'), "ask"
        )

    def test_asks_for_reply_with_fields_only(self):
        # gh apiは-f/-Fを付けると--method無しでもPOSTになる
        self.assertEqual(decision('gh api repos/o/r/pulls/1/comments/2/replies -f body="x"'), "ask")
        self.assertEqual(decision("gh api repos/o/r/pulls/1/reviews -F event=COMMENT"), "ask")
        self.assertEqual(decision('gh api repos/o/r/pulls/1/comments --raw-field body="x"'), "ask")

    def test_asks_for_write_with_input_file(self):
        self.assertEqual(decision("gh api repos/o/r/pulls/1/reviews --input review.json"), "ask")

    def test_asks_for_review_submit(self):
        self.assertEqual(
            decision("gh api repos/o/r/pulls/1/reviews/9/events --method POST -f event=COMMENT"), "ask"
        )

    def test_asks_for_review_graphql_mutation(self):
        self.assertEqual(decision("gh api graphql -f query='mutation { addPullRequestReviewThread }'"), "ask")

    # 読み取りと対象外は素通し

    def test_allows_reading_review_comments(self):
        self.assertIsNone(decision("gh api repos/o/r/pulls/1/comments"))

    def test_allows_other_graphql(self):
        self.assertIsNone(decision("gh api graphql -f query='{ viewer { login } }'"))

    def test_allows_pr_view(self):
        self.assertIsNone(decision("gh pr view 1"))

    def test_allows_help(self):
        self.assertIsNone(decision("gh pr comment --help"))


if __name__ == "__main__":
    unittest.main()
