#!/usr/bin/env python3
"""~/.claude/context の変更をcommitするhook。

- PostToolUse（Write・Edit）:書かれたファイルだけを、書いたセッションの
  Session・Transcript・Cwd付きでcommitする。後から git log で元の会話にたどれる
- Stop: 書き手のわからない残り（Bashやエディタでの変更）を、Writer: unknown でcommitする

何が起きても終了コード0で抜け、会話を止めない。
"""
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HOME = Path.home()
CONTEXT = HOME / ".claude" / "context"
LOCK = CONTEXT / ".git" / "index.lock"
LOCK_WAIT_SECONDS = 5.0


def tilde(path: str) -> str:
    home = str(HOME)
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def git(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(CONTEXT), *args], input=stdin, capture_output=True, text=True
    )


def project_name(top: str) -> str:
    base = str(HOME).strip("/").replace("/", "-")
    for prefix in (f"-{base}-", f"-{base.replace('.', '-')}-"):
        if top.startswith(prefix):
            return top[len(prefix):]
    return top


def build_message(changes: list[tuple[str, str]], trailers: list[str]) -> str:
    counts = Counter(status for status, _ in changes)
    tops = sorted({path.split("/")[0] if "/" in path else "." for _, path in changes})
    summary = ", ".join(f"{s} {counts[s]}" for s in "AMD" if counts[s])
    lines = [f"context: {', '.join(project_name(t) for t in tops)} ({summary})", ""]

    groups: dict[str, list[tuple[str, str]]] = {}
    for status, path in changes:
        parent, _, name = path.rpartition("/")
        groups.setdefault(parent, []).append((status, name))
    for parent in sorted(groups):
        lines.append(tilde(str(CONTEXT / parent if parent else CONTEXT)) + "/")
        lines.extend(f"  {s} {name}" for s, name in sorted(groups[parent], key=lambda c: c[1]))

    lines.append("")
    lines.extend(trailers)
    return "\n".join(lines) + "\n"


def staged_changes(*pathspec: str) -> list[tuple[str, str]]:
    diff = git("diff", "--cached", "--no-renames", "--name-status", "-z", "--", *pathspec)
    if diff.returncode != 0 or not diff.stdout:
        return []
    fields = diff.stdout.rstrip("\0").split("\0")
    return [(fields[i][0], fields[i + 1]) for i in range(0, len(fields) - 1, 2)]


def wait_for_lock() -> bool:
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while LOCK.exists():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def session_trailers(payload: dict) -> list[str]:
    trailers = []
    for label, key in (("Session", "session_id"), ("Transcript", "transcript_path"), ("Cwd", "cwd")):
        value = payload.get(key)
        if isinstance(value, str) and value:
            trailers.append(f"{label}: {value if label == 'Session' else tilde(value)}")
    return trailers


def commit_written_file(payload: dict) -> None:
    tool_input = payload.get("tool_input") or {}
    raw = tool_input.get("file_path")
    if not isinstance(raw, str):
        return
    path = Path(raw).expanduser().resolve()
    try:
        rel = path.relative_to(CONTEXT.resolve()).as_posix()
    except ValueError:
        return
    # 書き手の記録を失わないよう、他のセッションのロックが外れるのを待つ
    for _ in range(3):
        if not wait_for_lock():
            return
        if git("add", "--", rel).returncode != 0:
            continue
        changes = staged_changes(rel)
        if not changes:
            return
        message = build_message(changes, session_trailers(payload))
        if git("commit", "-q", "--no-verify", "-F", "-", "--", rel, stdin=message).returncode == 0:
            return


def sweep() -> None:
    if LOCK.exists() or git("add", "-A").returncode != 0:
        return
    changes = staged_changes()
    if changes:
        git("commit", "-q", "--no-verify", "-F", "-", stdin=build_message(changes, ["Writer: unknown"]))


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read())
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        payload = {}
    if not (CONTEXT / ".git").is_dir():
        return
    if payload.get("hook_event_name") == "PostToolUse":
        commit_written_file(payload)
    else:
        sweep()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
