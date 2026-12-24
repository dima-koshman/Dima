import json
import os
import pathlib
import shlex
import stat
import subprocess
import sys

import pytest

_SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/codex_notifications.py"


def _sync(codex_home: pathlib.Path, confirmation: str = "yes") -> str:
    result = subprocess.run(
        ["python3", str(_SCRIPT), "sync", f"--confirm={confirmation}"],
        env={"PATH": os.environ["PATH"], "CODEX_HOME": str(codex_home)},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def _make_stub(path: pathlib.Path, body: str) -> pathlib.Path:
    path.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _installed_handler(codex_home: pathlib.Path) -> list[str]:
    hooks = json.loads((codex_home / "hooks.json").read_text())["hooks"]["Stop"]
    return shlex.split(hooks[-1]["hooks"][0]["command"])


def test_sync_installs_a_stop_hook_and_preserves_existing_hooks(
    tmp_path: pathlib.Path,
) -> None:
    path = tmp_path / "hooks.json"
    existing_stop = {"hooks": [{"type": "command", "command": "echo '{}'"}]}
    existing_post_tool = [
        {"hooks": [{"type": "command", "command": "existing-post-tool"}]}
    ]
    path.write_text(
        json.dumps(
            {"hooks": {"Stop": [existing_stop], "PostToolUse": existing_post_tool}}
        )
    )

    _sync(tmp_path)

    hooks = json.loads(path.read_text())["hooks"]
    assert hooks["PostToolUse"] == existing_post_tool
    previous, added = hooks["Stop"]
    assert previous == existing_stop
    (handler,) = added["hooks"]
    assert handler["type"] == "command"
    executable, option, program = shlex.split(handler["command"])
    assert [executable, option] == ["/usr/bin/python3", "-c"]
    result = subprocess.run(
        [executable, option, program],
        input=json.dumps({"hook_event_name": "SessionStart"}),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == {}


def test_sync_updates_its_existing_handler_in_place(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "hooks.json"
    old_handler = {
        "type": "command",
        "command": "old-notification-command",
        "statusMessage": "Send a Codex completion notification",
    }
    other_handler = {"type": "command", "command": "other-user-command"}
    path.write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [old_handler, other_handler]}]}})
    )

    _sync(tmp_path)

    (group,) = json.loads(path.read_text())["hooks"]["Stop"]
    updated, other = group["hooks"]
    assert shlex.split(updated["command"])[:2] == ["/usr/bin/python3", "-c"]
    assert other == other_handler


def test_sync_is_idempotent(tmp_path: pathlib.Path) -> None:
    _sync(tmp_path)
    path = tmp_path / "hooks.json"
    installed = path.read_bytes()

    _sync(tmp_path)

    assert path.read_bytes() == installed


def test_sync_previews_without_writing(tmp_path: pathlib.Path) -> None:
    codex_home = tmp_path / "codex"

    assert "Would install" in _sync(codex_home, confirmation="no")

    assert not codex_home.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS notification hook")
@pytest.mark.parametrize(
    ("ancestor_cmd", "extra_env", "should_notify"),
    [
        ("/opt/homebrew/bin/codex --model gpt-6.3-astra", {}, True),
        ("/opt/homebrew/bin/codex exec --sandbox read-only", {}, False),
        ("/opt/homebrew/bin/codex -m gpt-6.3-astra exec hi", {}, False),
        ("/opt/homebrew/bin/codex review --base main", {}, False),
        ("/opt/homebrew/bin/codex", {"CODEX_NON_INTERACTIVE": "1"}, False),
        ("/opt/homebrew/bin/codex", {"AGENT_NOTIFY_SILENT": "1"}, False),
    ],
)
def test_stop_hook_suppresses_non_interactive_runs(
    tmp_path: pathlib.Path,
    ancestor_cmd: str,
    extra_env: dict[str, str],
    should_notify: bool,
) -> None:
    _sync(tmp_path)
    marker = tmp_path / "notified.txt"
    ps_stub = _make_stub(
        tmp_path / "ps",
        f"print('1 {ancestor_cmd}')\n",
    )
    osa_stub = _make_stub(
        tmp_path / "osascript",
        f"import pathlib, sys\npathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n",
    )
    env = {
        "PATH": os.environ["PATH"],
        "AGENT_NOTIFY_PS": str(ps_stub),
        "AGENT_NOTIFY_OSASCRIPT": str(osa_stub),
        **extra_env,
    }
    res = subprocess.run(
        _installed_handler(tmp_path),
        input=json.dumps({"hook_event_name": "Stop", "cwd": "/tmp/demo-proj"}),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(res.stdout) == {}
    assert marker.exists() is should_notify
    if should_notify:
        assert "demo-proj" in marker.read_text()
