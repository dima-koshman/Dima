"""Install and run the macOS notification for Codex's Stop hook."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shlex
import tempfile

_STATUS_MESSAGE = "Send a Codex completion notification"

# Include the program in the hook definition so Codex reviews changes to the code it runs.
_NOTIFICATION_PROGRAM = """\
import json
import os
import pathlib
import shlex
import subprocess
import sys

_VALUE_FLAGS = {
    "-c", "--config", "-m", "--model", "-p", "--profile", "-C", "--cd",
    "-s", "--sandbox", "--enable", "--disable", "--add-dir",
    "--local-provider", "-i", "--image",
}

def _is_non_interactive():
    if os.environ.get("AGENT_NOTIFY_SILENT", "").strip():
        return True
    if os.environ.get("CODEX_NON_INTERACTIVE", "").strip().lower() in ("1", "true", "yes"):
        return True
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
        line = proc.stdout.strip()
        if not line:
            break
        parts = line.split(None, 1)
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
            if idx < len(toks) and os.path.basename(toks[idx]) == "codex":
                i = idx + 1
                while i < len(toks):
                    tok = toks[i]
                    if tok == "--":
                        break
                    if tok in _VALUE_FLAGS:
                        i += 2
                        continue
                    if tok.startswith("-"):
                        i += 1
                        continue
                    if tok in ("exec", "e", "review"):
                        return True
                    break
        if next_pid == pid:
            break
        pid = next_pid
    return False

event = json.load(sys.stdin)
if sys.platform == "darwin" and event.get("hook_event_name") == "Stop" and not _is_non_interactive():
    project = pathlib.Path(event.get("cwd") or os.getcwd()).name
    osa_bin = os.environ.get("AGENT_NOTIFY_OSASCRIPT", "/usr/bin/osascript")
    subprocess.run(
        [
            osa_bin,
            "-e",
            "on run argv",
            "-e",
            (
                'display notification "Turn complete" with title "Codex" '
                'subtitle (item 1 of argv) sound name "Ping"'
            ),
            "-e",
            "end run",
            "--",
            project,
        ],
        check=True,
        timeout=5,
    )
print("{}")
"""


def _read_optional(path: pathlib.Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _sync(confirmed: bool) -> None:
    codex_home = pathlib.Path(
        os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex"
    )
    path = (codex_home.expanduser() / "hooks.json").resolve()
    original = _read_optional(path)
    config = json.loads(original) if original is not None else {}
    groups = config.setdefault("hooks", {}).setdefault("Stop", [])
    handler = {
        "type": "command",
        "command": shlex.join(["/usr/bin/python3", "-c", _NOTIFICATION_PROGRAM]),
        "timeout": 10,
        "statusMessage": _STATUS_MESSAGE,
    }
    installed = next(
        (
            hook
            for group in groups
            for hook in group["hooks"]
            if hook.get("type") == "command"
            and hook.get("statusMessage") == _STATUS_MESSAGE
        ),
        None,
    )
    if installed is not None and all(
        installed.get(key) == value for key, value in handler.items()
    ):
        print(f"Codex completion hook already installed in {path}")
        return

    if not confirmed:
        print(
            f"Would install the Codex completion hook in {path}. Pass --confirm=yes to apply."
        )
        return

    if installed is None:
        groups.append({"hooks": [handler]})
    else:
        installed.update(handler)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as file:
        temporary = pathlib.Path(file.name)
        try:
            file.write(json.dumps(config, indent=2) + "\n")
            file.flush()
            if _read_optional(path) != original:
                raise RuntimeError(f"{path} changed during sync. Run the task again.")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    print(
        f"Installed the Codex completion hook in {path}. Review it in Codex with /hooks."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    sync = commands.add_parser(
        "sync", help="add the completion hook to the user's Codex hooks"
    )
    sync.add_argument("--confirm", default="no")
    args = parser.parse_args()
    _sync(args.confirm.casefold() == "yes")


if __name__ == "__main__":
    main()
