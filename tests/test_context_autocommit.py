import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "context-autocommit.py"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


class ContextAutocommitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.context = self.home / ".claude" / "context"
        self.context.mkdir(parents=True)
        self.project = f"-{str(self.home).strip('/').replace('/', '-')}-repo"
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def init_repo(self):
        git(self.context, "init", "-q")
        self.write(f"{self.project}/notes/keep.md", "keep")
        self.write(f"{self.project}/notes/old.md", "old")
        git(self.context, "add", "-A")
        git(self.context, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init")

    def write(self, rel, text):
        path = self.context / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def run_hook(self, payload):
        stdin = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run(
            ["python3", str(HOOK)], input=stdin, capture_output=True, text=True, env=self.env
        )

    def stop(self):
        return self.run_hook({
            "session_id": "sess-1",
            "transcript_path": str(self.home / ".claude/projects/-x/sess-1.jsonl"),
            "cwd": str(self.home / "repo"),
            "hook_event_name": "Stop",
        })

    def wrote(self, path, tool="Edit"):
        return self.run_hook({
            "session_id": "sess-2",
            "transcript_path": str(self.home / ".claude/projects/-x/sess-2.jsonl"),
            "cwd": str(self.home / "repo"),
            "hook_event_name": "PostToolUse",
            "tool_name": tool,
            "tool_input": {"file_path": str(path)},
        })

    def commit_count(self):
        return int(git(self.context, "rev-list", "--count", "HEAD").strip())

    def last_message(self):
        return git(self.context, "log", "-1", "--format=%B").strip()

    # 書いた瞬間のcommit

    def test_write_commits_only_that_file_with_its_session(self):
        self.init_repo()
        path = self.write(f"{self.project}/adr/new.md", "new")
        self.write(f"{self.project}/notes/keep.md", "changed by someone else")

        result = self.wrote(path, tool="Write")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.commit_count(), 2)
        self.assertEqual(
            self.last_message(),
            "\n".join([
                "context: repo (A 1)",
                "",
                f"~/.claude/context/{self.project}/adr/",
                "  A new.md",
                "",
                "Session: sess-2",
                "Transcript: ~/.claude/projects/-x/sess-2.jsonl",
                "Cwd: ~/repo",
            ]),
        )
        self.assertIn("keep.md", git(self.context, "status", "--porcelain"))

    def test_edit_records_modification(self):
        self.init_repo()
        path = self.write(f"{self.project}/notes/keep.md", "changed")
        self.wrote(path)
        self.assertIn("  M keep.md", self.last_message())

    def test_ignores_writes_outside_context(self):
        self.init_repo()
        outside = self.home / "repo" / "a.md"
        outside.parent.mkdir(parents=True)
        outside.write_text("a")
        result = self.wrote(outside)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.commit_count(), 1)

    def test_waits_for_a_short_lock(self):
        self.init_repo()
        path = self.write(f"{self.project}/notes/keep.md", "changed")
        lock = self.context / ".git" / "index.lock"
        lock.write_text("")
        threading.Thread(target=lambda: (time.sleep(0.4), lock.unlink())).start()
        result = self.wrote(path)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.commit_count(), 2)
        self.assertIn("Session: sess-2", self.last_message())

    # ターンの終わりの掃除

    def test_does_nothing_without_git(self):
        self.write("a.md", "a")
        result = self.stop()
        self.assertEqual(result.returncode, 0)
        self.assertFalse((self.context / ".git").exists())

    def test_does_not_commit_without_changes(self):
        self.init_repo()
        result = self.stop()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.commit_count(), 1)

    def test_sweep_groups_by_directory_without_claiming_a_session(self):
        self.init_repo()
        self.write(f"{self.project}/adr/new.md", "new")
        self.write(f"{self.project}/notes/keep.md", "changed")
        (self.context / f"{self.project}/notes/old.md").unlink()

        result = self.stop()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.commit_count(), 2)
        self.assertEqual(
            self.last_message(),
            "\n".join([
                "context: repo (A 1, M 1, D 1)",
                "",
                f"~/.claude/context/{self.project}/adr/",
                "  A new.md",
                f"~/.claude/context/{self.project}/notes/",
                "  M keep.md",
                "  D old.md",
                "",
                "Writer: unknown",
            ]),
        )

    def test_root_file_uses_context_directory(self):
        self.init_repo()
        self.write(".gitignore", "*.zip\n")
        self.stop()
        message = self.last_message()
        self.assertIn("context: . (A 1)", message)
        self.assertIn("~/.claude/context/\n  A .gitignore", message)

    def test_sweep_skips_quietly_when_locked(self):
        self.init_repo()
        self.write(f"{self.project}/notes/keep.md", "changed")
        (self.context / ".git" / "index.lock").write_text("")
        result = self.stop()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.commit_count(), 1)

    def test_invalid_input_falls_back_to_sweep(self):
        self.init_repo()
        self.write(f"{self.project}/notes/keep.md", "changed")
        result = self.run_hook("not json")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.commit_count(), 2)
        self.assertIn("Writer: unknown", self.last_message())


if __name__ == "__main__":
    unittest.main()
