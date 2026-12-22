"""filter-sessions.pyのテスト。

実行: python3 -m unittest test_filter_sessions -v （scripts/ディレクトリで）
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).parent / "filter-sessions.py"
_SPEC = importlib.util.spec_from_file_location("filter_sessions", SCRIPT)
fs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fs)

DAY = "2026-07-06"


def utc(date_str: str, hhmm: str = "12:00") -> str:
    """ローカルTZの日時を、セッションJSONLと同じUTCのISO形式にする。"""
    local = datetime.strptime(f"{date_str} {hhmm}", "%Y-%m-%d %H:%M").astimezone()
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def entry(role: str, content, date_str: str = DAY, hhmm: str = "12:00", **extra) -> dict:
    return {"type": role, "timestamp": utc(date_str, hhmm), "message": {"content": content}, **extra}


def write_session(path: Path, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 実物のJSONLと同じく、区切りに空白を入れない
    path.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in entries))


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.projects = Path(self.tmp.name) / "projects"
        self.projects.mkdir()


class TestExtractMessages(TempDirTestCase):
    def _extract(self, entries: list[dict]) -> list[tuple[str, str]]:
        path = self.projects / "proj-a" / "sid-1.jsonl"
        write_session(path, entries)
        return [(m["role"], m["text"]) for m in fs.extract_messages(path, DAY)]

    def test_typeがuserとassistant以外のエントリを捨てる(self):
        self.assertEqual(self._extract([
            entry("user", "こんにちは"),
            entry("attachment", "添付"),
            {"type": "system", "timestamp": utc(DAY), "content": "system msg"},
            {"type": "ai-title", "title": "タイトル"},
            entry("assistant", [{"type": "text", "text": "応答です"}]),
        ]), [("user", "こんにちは"), ("assistant", "応答です")])

    def test_command系タグを含むuserメッセージを除外する(self):
        self.assertEqual(self._extract([
            entry("user", "<command-name>/clear</command-name>"),
            entry("user", "<command-message>foo</command-message>\n<command-args></command-args>"),
            entry("user", "<local-command-caveat>注意</local-command-caveat>"),
            entry("user", "<local-command-stdout>コマンド出力</local-command-stdout>"),
            entry("user", "普通の発言"),
        ]), [("user", "普通の発言")])

    def test_isMetaがtrueのuserエントリを除外する(self):
        self.assertEqual(self._extract([
            entry("user", "メタエントリ", isMeta=True),
            entry("user", "本人の発言"),
        ]), [("user", "本人の発言")])

    def test_userのlistコンテンツはtext要素のみ採用しtool_resultを捨てる(self):
        self.assertEqual(self._extract([
            entry("user", [{"type": "tool_result", "content": "ツール実行結果"}]),
            entry("user", [
                {"type": "text", "text": "listの中の発言"},
                {"type": "tool_result", "content": "結果"},
            ]),
        ]), [("user", "listの中の発言")])

    def test_assistantのthinkingとtool_useを捨てtextのみ連結する(self):
        self.assertEqual(self._extract([
            entry("assistant", [
                {"type": "thinking", "thinking": "思考の中身"},
                {"type": "text", "text": "前半。"},
                {"type": "tool_use", "name": "Bash", "input": {}},
                {"type": "text", "text": "後半。"},
            ]),
            entry("assistant", [{"type": "thinking", "thinking": "思考のみ"}]),
        ]), [("assistant", "前半。\n後半。")])

    def test_日をまたぐセッションからは指定日の発言だけを抽出する(self):
        self.assertEqual(self._extract([
            entry("user", "前日の深夜", "2026-07-05", "23:59"),
            entry("user", "当日の最初", DAY, "00:00"),
            entry("user", "当日の最後", DAY, "23:59"),
            entry("user", "翌日", "2026-07-07", "00:00"),
        ]), [("user", "当日の最初"), ("user", "当日の最後")])

    def test_timestampが無いか壊れた発言は捨てる(self):
        self.assertEqual(self._extract([
            {"type": "user", "message": {"content": "時刻なし"}},
            {"type": "user", "timestamp": "broken", "message": {"content": "壊れた時刻"}},
            entry("user", "時刻あり"),
        ]), [("user", "時刻あり")])


class TestBuildParts(TempDirTestCase):
    def _write(self, name: str, entries: list[dict]) -> None:
        write_session(self.projects / "proj-a" / f"{name}.jsonl", entries)

    def _joined(self) -> str:
        return "\n".join(fs.build_parts(DAY, self.projects)[1])

    def test_当日のセッションを最初の時刻順に時刻つきで並べる(self):
        self._write("sid-late", [entry("user", "遅い方", hhmm="19:05")])
        self._write("sid-early", [entry("user", "早い方", hhmm="09:00")])
        self._write("sid-other", [entry("user", "別の日", "2026-07-07")])
        header, parts = fs.build_parts(DAY, self.projects)
        self.assertEqual(header, "当日2 session中、発言あり2件")
        self.assertEqual(len(parts), 1)
        self.assertIn("[19:05 user] 遅い方", parts[0])
        self.assertLess(parts[0].index("sid-early"), parts[0].index("sid-late"))

    def test_多い日は発言を1件も省かずに塊へ分ける(self):
        expected = [f"発言{i:03}" for i in range(100)]
        self._write("sid-long", [entry("user", t + "長" * 1500) for t in expected])
        _, parts = fs.build_parts(DAY, self.projects)
        self.assertGreater(len(parts), 1)
        found = [t for part in parts for t in expected if t in part]
        self.assertEqual(found, expected)
        for part in parts:
            self.assertTrue(part.startswith("### session sid-long"))
            self.assertLessEqual(len(part), fs.MAX_CHARS_PER_PART * 1.01)

    def test_forkで複製された発言は一度だけ数える(self):
        original = entry("user", "元の発言", hhmm="10:00")
        self._write("sid-1", [original])
        self._write("sid-2", [original, entry("user", "fork後の発言", hhmm="11:00")])
        text = self._joined()
        self.assertEqual(text.count("元の発言"), 1)
        self.assertIn("fork後の発言", text)

    def test_差し込みのsystem_reminderを除き長い発言は切り詰める(self):
        self._write("sid-1", [
            entry("user", "<system-reminder>\n自動の通知\n</system-reminder>"),
            entry("user", "<system-reminder>通知</system-reminder>\n本人の発言"),
            entry("user", "長" * 9000),
            entry("assistant", "答" * 9000),
        ])
        text = self._joined()
        self.assertNotIn("通知", text)
        self.assertIn("本人の発言", text)
        self.assertIn("以下略", text)
        self.assertEqual(text.count("長"), fs.MAX_CHARS["user"])
        self.assertEqual(text.count("答"), fs.MAX_CHARS["assistant"])


class TestCli(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.out = Path(self.tmp.name) / "out"

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--projects-dir", str(self.projects),
             "--out-dir", str(self.out), *args],
            capture_output=True, text=True,
        )

    def test_データなしなら前回の塊を消して該当なしを出す(self):
        self.out.mkdir()
        (self.out / "sessions-part-01.txt").write_text("前回の残り")
        (self.out / "slack.md").write_text("ほかの収集")
        result = self._run("--date", DAY)
        self.assertEqual(result.returncode, 0)
        self.assertIn("該当なし", result.stdout)
        self.assertEqual([p.name for p in self.out.iterdir()], ["slack.md"])

    def test_date省略時は今日をローカルTZで対象にし塊のパスを出す(self):
        today = datetime.now().strftime("%Y-%m-%d")
        write_session(self.projects / "proj-a" / "sid-today.jsonl", [entry("user", "今日の発言", today)])
        result = self._run()
        self.assertEqual(result.returncode, 0)
        part = self.out / "sessions-part-01.txt"
        self.assertIn(str(part), result.stdout)
        self.assertIn("今日の発言", part.read_text())


if __name__ == "__main__":
    unittest.main()
