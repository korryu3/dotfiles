#!/usr/bin/env python3
"""session JSONLから指定日のテキストのみを抽出する前処理。

~/.claude/projects/配下のセッションJSONLを直接スキャンし、
エントリのtimestamp（UTC）をローカルTZに変換して当日判定する。
（history.jsonlはCLI専用でDesktop版が書き込まないため、インデックスとして使わない）

/reflect skillのcollect-sessions agentが使用する。
使い方: python3 filter-sessions.py --date YYYY-MM-DD --out-dir <ディレクトリ>
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

# ハーネスが注入するシステムテキスト。これを含むuserメッセージは本人の発言ではない
_INJECTED_TAGS = (
    "<command-name>",
    "<command-message>",
    "<local-command-caveat>",
    "<local-command-stdout>",
)

_SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)

_TS_KEY = '"timestamp":"'


def _to_local(raw: str) -> datetime | None:
    """ISO形式のtimestampをローカルTZに変換する。読めなければNone。"""
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def _first_local_ts_for_date(session_path: Path, date_str: str) -> datetime | None:
    """セッション内で指定日（ローカルTZ）に属する最初のtimestampを返す。なければNone。

    行全体のjson.loadsを避け、timestamp部分だけを文字列で切り出して判定する
    （セッションJSONLは1行が大きいことがあるため）。
    """
    with open(session_path, errors="replace") as f:
        for line in f:
            idx = line.find(_TS_KEY)
            if idx < 0:
                continue
            raw = line[idx + len(_TS_KEY) : idx + len(_TS_KEY) + 32]
            end = raw.find('"')
            if end < 0:
                continue
            local_ts = _to_local(raw[:end])
            if local_ts and local_ts.strftime("%Y-%m-%d") == date_str:
                return local_ts
    return None


def session_files_for_date(projects_dir: Path, date_str: str) -> list[Path]:
    """指定日（ローカルTZ）のエントリを含むセッションJSONLを、当日最初の時刻順で返す。"""
    day_start = datetime.strptime(date_str, "%Y-%m-%d").astimezone()
    hits: list[tuple[datetime, Path]] = []
    for session_path in projects_dir.glob("*/*.jsonl"):
        # 当日開始より前に最終更新されたファイルは当日のエントリを含み得ない
        mtime = datetime.fromtimestamp(session_path.stat().st_mtime, tz=timezone.utc)
        if mtime.astimezone() < day_start:
            continue
        first_ts = _first_local_ts_for_date(session_path, date_str)
        if first_ts is not None:
            hits.append((first_ts, session_path))
    hits.sort(key=lambda pair: pair[0])
    return [path for _, path in hits]


def extract_messages(session_path: Path, date_str: str) -> list[dict]:
    """session JSONLから、指定日（ローカルTZ）のuser/assistantのテキスト発言のみを抽出する。

    セッションは日をまたいで続くことがあるため、ファイル単位ではなく発言単位で日付を見る。
    """
    messages: list[dict] = []
    with open(session_path, errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            entry_type = entry.get("type")
            if entry_type not in ("user", "assistant"):
                continue
            if entry.get("isMeta"):
                continue
            local_ts = _to_local(entry.get("timestamp") or "")
            if local_ts is None or local_ts.strftime("%Y-%m-%d") != date_str:
                continue
            content = entry.get("message", {}).get("content")
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                text = "\n".join(
                    item.get("text", "")
                    for item in content
                    if item.get("type") == "text"
                )
            else:
                text = ""
            if entry_type == "user" and any(tag in text for tag in _INJECTED_TAGS):
                continue
            text = _SYSTEM_REMINDER.sub("", text).strip()
            if not text:
                continue
            messages.append(
                {"time": local_ts.strftime("%H:%M"), "role": entry_type, "text": text}
            )
    return messages


# 1件の発言から残す文字数。本人の発言は、長い貼り付け以外ほぼ全文が残る。
# assistantの発言は結論が先頭に来るので、先頭だけで足りる
MAX_CHARS = {"user": 2000, "assistant": 300}
# 1体のsubagentが一度に読む量の目安
MAX_CHARS_PER_PART = 80_000


def _format_message(message: dict) -> str:
    text = message["text"]
    limit = MAX_CHARS[message["role"]]
    if len(text) > limit:
        text = text[:limit] + "…（以下略）"
    return f"[{message['time']} {message['role']}] {text}"


def _messages_by_session(session_paths: list[Path], date_str: str) -> list[tuple[str, list[str]]]:
    """（セッションの見出し, 発言の行）の並びを返す。発言の無いセッションは含めない。"""
    sessions = []
    # forkや再開をすると、元の会話が時刻ごと別ファイルに複製される。二重に数えない
    seen: set[tuple[str, str, str]] = set()
    for session_path in session_paths:
        lines = []
        for m in extract_messages(session_path, date_str):
            key = (m["time"], m["role"], m["text"])
            if key not in seen:
                seen.add(key)
                lines.append(_format_message(m))
        if lines:
            heading = f"### session {session_path.stem}（project: {session_path.parent.name}）"
            sessions.append((heading, lines))
    return sessions


def _pack(sessions: list[tuple[str, list[str]]]) -> list[str]:
    """発言を順番どおりに、MAX_CHARS_PER_PARTを目安にした塊に詰める。

    1つに収まらないセッションは発言の切れ目で分け、続きの塊にも見出しを付ける。
    """
    parts: list[str] = []
    current: list[str] = []
    size = 0
    for heading, lines in sessions:
        pending: str | None = heading
        for line in lines:
            added = len(line) + (len(pending) if pending else 0)
            if current and size + added > MAX_CHARS_PER_PART:
                parts.append("\n".join(current))
                current, size = [], 0
                pending = pending or f"{heading}（前の塊の続き）"
            if pending:
                current.append(pending)
                size += len(pending)
                pending = None
            current.append(line)
            size += len(line)
    if current:
        parts.append("\n".join(current))
    return parts


def build_parts(date_str: str, projects_dir: Path) -> tuple[str, list[str]]:
    """指定日の統計1行と、発言テキストの塊を返す。該当なしなら塊は空。"""
    session_paths = session_files_for_date(projects_dir, date_str)
    sessions = _messages_by_session(session_paths, date_str)
    header = f"当日{len(session_paths)} session中、発言あり{len(sessions)}件"
    return header, _pack(sessions)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                        help="対象日 YYYY-MM-DD（デフォルト: 今日。ローカルTZ基準）")
    parser.add_argument("--projects-dir", type=Path,
                        default=Path.home() / ".claude" / "projects")
    parser.add_argument("--out-dir", type=Path, required=True,
                        help="塊を書き出すディレクトリ（sessions-part-NN.txt）")
    args = parser.parse_args()

    header, parts = build_parts(args.date, args.projects_dir)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for old in args.out_dir.glob("sessions-part-*.txt"):
        old.unlink()
    print(header)
    if not parts:
        print("該当なし")
    for i, part in enumerate(parts, 1):
        path = args.out_dir / f"sessions-part-{i:02}.txt"
        path.write_text(part + "\n")
        print(f"{path}（{len(part)}文字）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
