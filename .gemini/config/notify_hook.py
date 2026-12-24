#!/usr/bin/env python3
"""Antigravity macOS notification hook for Stop and PreToolUse(ask_question)."""

from __future__ import annotations

import datetime
import json
import os
import shlex
import subprocess
import sys


def _non_interactive_reason(data: dict[str, object]) -> str | None:
    if os.environ.get("AGENT_NOTIFY_SILENT", "").strip():
        return "AGENT_NOTIFY_SILENT"
    if data.get("parentConversationId"):
        return "parentConversationId"
    if data.get("nonInteractive"):
        return "nonInteractive"
    if data.get("printMode"):
        return "printMode"
    ps_bin = os.environ.get("AGENT_NOTIFY_PS", "/bin/ps")
    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            break
        try:
            proc = subprocess.run(
                [ps_bin, "-o", "ppid=,args=", "-p", str(pid)],
                capture_output=True,
                text=True,
                timeout=2,
            )
        except Exception:
            break
        parts = proc.stdout.strip().split(None, 1)
        if len(parts) < 2:
            break
        try:
            next_pid = int(parts[0])
        except ValueError:
            break
        try:
            toks = shlex.split(parts[1])
        except ValueError:
            toks = parts[1].split()
        for idx in (0, 1):
            if idx < len(toks) and os.path.basename(toks[idx]) == "agy":
                for tok in toks[idx + 1 :]:
                    if tok == "--":
                        break
                    if tok in ("-p", "--print", "--prompt"):
                        return f"agy_flag:{tok}"
        if next_pid == pid:
            break
        pid = next_pid
    return None


def _write_log(entry: dict[str, object]) -> None:
    default_log = os.path.expanduser("~/.gemini/antigravity/log/notify-hook.log")
    log_path = os.environ.get("AGENT_NOTIFY_LOG", default_log)
    if not log_path:
        return
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, separators=(",", ":")) + "\n")
    except Exception:
        pass


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "stop"
    data: dict[str, object] = {}
    try:
        raw = sys.stdin.read()
        if raw.strip():
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data = parsed
    except Exception:
        pass

    reason = str(data.get("terminationReason", "") or "")
    fully_idle = bool(data.get("fullyIdle", True))
    suppressed_by: str | None = None

    if sys.platform != "darwin":
        suppressed_by = f"platform:{sys.platform}"
    elif mode == "stop" and not fully_idle:
        suppressed_by = "not_fully_idle"
    elif mode == "stop" and reason in ("USER_CANCELED", "TERMINAL_STEP_TYPE"):
        suppressed_by = f"reason:{reason}"
    else:
        suppressed_by = _non_interactive_reason(data)

    notified = False
    osa_rc: int | None = None
    osa_stderr = ""

    if suppressed_by is None:
        ws_paths = data.get("workspacePaths")
        if isinstance(ws_paths, list) and ws_paths:
            ws = str(ws_paths[0])
        else:
            ws = os.getcwd()
        subtitle = os.path.basename(ws.rstrip("/")) or ws
        if mode == "ask":
            msg = "Antigravity has a question"
            sound = "Ping"
        else:
            msg = "Turn ended with an error" if reason == "ERROR" else "Turn complete"
            sound = "Basso" if reason == "ERROR" else "Ping"
        osa_bin = os.environ.get("AGENT_NOTIFY_OSASCRIPT", "/usr/bin/osascript")
        try:
            proc = subprocess.run(
                [
                    osa_bin,
                    "-e",
                    "on run argv",
                    "-e",
                    (
                        'display notification (item 1 of argv) with title "Antigravity" '
                        "subtitle (item 2 of argv) sound name (item 3 of argv)"
                    ),
                    "-e",
                    "end run",
                    "--",
                    msg,
                    subtitle,
                    sound,
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            osa_rc = proc.returncode
            osa_stderr = (proc.stderr or "").strip()
            notified = proc.returncode == 0
        except Exception as exc:
            osa_stderr = repr(exc)

    _write_log(
        {
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec="seconds"
            ),
            "mode": mode,
            "reason": reason,
            "fullyIdle": fully_idle,
            "parentConversationId": data.get("parentConversationId"),
            "nonInteractive": data.get("nonInteractive"),
            "printMode": data.get("printMode"),
            "suppressed_by": suppressed_by,
            "notified": notified,
            "osa_rc": osa_rc,
            "osa_stderr": osa_stderr,
        }
    )

    if mode == "ask":
        print('{"decision":"allow"}')
    else:
        print("{}")


if __name__ == "__main__":
    main()
