import json
import os
import pathlib
import shlex
import stat
import subprocess
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_CLAUDE_SETTINGS = _ROOT / ".claude/settings.json"
_AGY_HOOKS = _ROOT / ".gemini/config/hooks.json"


def _make_stub(path: pathlib.Path, body: str) -> pathlib.Path:
    path.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _run_hook(
    command: str,
    payload: dict[str, object],
    tmp_path: pathlib.Path,
    ancestor_cmd: str,
    extra_env: dict[str, str] | None = None,
) -> tuple[str, bool, str]:
    marker = tmp_path / "notified.txt"
    ps_stub = _make_stub(tmp_path / "ps", f"print('1 {ancestor_cmd}')\n")
    osa_stub = _make_stub(
        tmp_path / "osascript",
        f"import pathlib, sys\npathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n",
    )
    env = {
        "PATH": os.environ["PATH"],
        "AGENT_NOTIFY_PS": str(ps_stub),
        "AGENT_NOTIFY_OSASCRIPT": str(osa_stub),
        **(extra_env or {}),
    }
    res = subprocess.run(
        shlex.split(command),
        input=json.dumps(payload),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout, marker.exists(), marker.read_text() if marker.exists() else ""


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS notification hook")
@pytest.mark.parametrize(
    ("ancestor_cmd", "extra_env", "should_notify"),
    [
        ("/opt/homebrew/bin/claude --model opus", {}, True),
        ('/opt/homebrew/bin/claude -p "review diff"', {}, False),
        ('/opt/homebrew/bin/claude --print "review diff"', {}, False),
        ("/opt/homebrew/bin/claude", {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, False),
        ("/opt/homebrew/bin/claude", {"AGENT_NOTIFY_SILENT": "1"}, False),
    ],
)
def test_claude_stop_and_pretool_suppress_non_interactive_runs(
    tmp_path: pathlib.Path,
    ancestor_cmd: str,
    extra_env: dict[str, str],
    should_notify: bool,
) -> None:
    hooks = json.loads(_CLAUDE_SETTINGS.read_text())["hooks"]
    for event_name in ("Stop", "StopFailure", "Notification", "PreToolUse"):
        cmd = hooks[event_name][0]["hooks"][0]["command"]
        event_dir = tmp_path / event_name
        event_dir.mkdir()
        stdout, notified, text = _run_hook(
            cmd, {"cwd": "/tmp/demo-app"}, event_dir, ancestor_cmd, extra_env
        )
        assert stdout == ""
        assert notified is should_notify
        if should_notify:
            assert "demo-app" in text


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS notification hook")
@pytest.mark.parametrize(
    ("payload_extra", "ancestor_cmd", "extra_env", "should_notify"),
    [
        ({}, "/opt/homebrew/bin/agy", {}, True),
        ({}, '/opt/homebrew/bin/agy -p "hi"', {}, False),
        ({}, '/opt/homebrew/bin/agy --print "hi"', {}, False),
        ({"parentConversationId": "parent-1"}, "/opt/homebrew/bin/agy", {}, False),
        ({}, "/opt/homebrew/bin/agy", {"AGENT_NOTIFY_SILENT": "1"}, False),
    ],
)
def test_agy_stop_and_ask_question_suppress_non_interactive_runs(
    tmp_path: pathlib.Path,
    payload_extra: dict[str, object],
    ancestor_cmd: str,
    extra_env: dict[str, str],
    should_notify: bool,
) -> None:
    hooks = json.loads(_AGY_HOOKS.read_text())["notifications"]
    repo_script = shlex.quote(str(_ROOT / ".gemini/config/notify_hook.py"))
    stop_cmd = hooks["Stop"][0]["command"].replace(
        "~/.gemini/config/notify_hook.py", repo_script
    )
    ask_cmd = hooks["PreToolUse"][0]["hooks"][0]["command"].replace(
        "~/.gemini/config/notify_hook.py", repo_script
    )
    test_env = {"AGENT_NOTIFY_LOG": "", **extra_env}

    stop_dir = tmp_path / "stop"
    stop_dir.mkdir()
    stop_out, stop_notified, stop_text = _run_hook(
        stop_cmd,
        {
            "workspacePaths": ["/tmp/demo-app"],
            "fullyIdle": True,
            "terminationReason": "NO_TOOL_CALL",
            **payload_extra,
        },
        stop_dir,
        ancestor_cmd,
        test_env,
    )
    assert json.loads(stop_out) == {}
    assert stop_notified is should_notify
    if should_notify:
        assert "demo-app" in stop_text

    ask_dir = tmp_path / "ask"
    ask_dir.mkdir()
    ask_out, ask_notified, ask_text = _run_hook(
        ask_cmd,
        {"workspacePaths": ["/tmp/demo-app"], **payload_extra},
        ask_dir,
        ancestor_cmd,
        test_env,
    )
    assert json.loads(ask_out) == {"decision": "allow"}
    assert ask_notified is should_notify
    if should_notify:
        assert "demo-app" in ask_text
