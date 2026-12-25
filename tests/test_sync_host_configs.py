import json
import os
import pathlib
import re
import subprocess

_REPO = pathlib.Path(__file__).resolve().parents[1]
_SCRIPT = _REPO / "scripts/sync_host_configs.py"
_FULL_SYNC = "Setup: full sync this project to host"


def _sync(home: pathlib.Path, *args: str) -> str:
    result = subprocess.run(
        ["python3", str(_SCRIPT), *args],
        env={"PATH": os.environ["PATH"], "HOME": str(home)},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def _load_tasks() -> dict[str, dict]:
    text = (_REPO / ".vscode/tasks.json").read_text(encoding="utf-8")
    without_comments = re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE)
    return {task["label"]: task for task in json.loads(without_comments)["tasks"]}


def _expand(tasks: dict[str, dict], label: str) -> list[dict]:
    task = tasks[label]
    dependencies = task.get("dependsOn", [])
    if isinstance(dependencies, str):
        dependencies = [dependencies]
    return [task, *(t for name in dependencies for t in _expand(tasks, name))]


def test_confirmed_sync_writes_only_the_named_harness(tmp_path: pathlib.Path) -> None:
    _sync(tmp_path, "claude", "--confirm=yes")

    written = [p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file()]
    assert written == [pathlib.Path(".claude/settings.json")]
    assert (tmp_path / written[0]).read_bytes() == (
        _REPO / ".claude/settings.json"
    ).read_bytes()


def test_every_configured_source_exists(tmp_path: pathlib.Path) -> None:
    output = _sync(
        tmp_path, "claude", "opencode", "antigravity", "vscode", "--confirm=yes"
    )

    assert "source file not found" not in output


def test_unconfirmed_sync_writes_nothing(tmp_path: pathlib.Path) -> None:
    _sync(tmp_path, "claude")

    assert list(tmp_path.iterdir()) == []


def test_overwritten_file_is_backed_up(tmp_path: pathlib.Path) -> None:
    settings = tmp_path / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text('{"hostOnly": true}')

    _sync(tmp_path, "claude", "--confirm=yes")

    backup = tmp_path / ".claude/settings.json.bak"
    assert backup.read_text() == '{"hostOnly": true}'


def test_full_sync_task_never_prompts() -> None:
    tasks = _expand(_load_tasks(), _FULL_SYNC)

    prompting = [task["label"] for task in tasks if "${input:" in json.dumps(task)]
    assert prompting == []


def test_full_sync_task_manages_skills_globally() -> None:
    tasks = _expand(_load_tasks(), _FULL_SYNC)

    skills_commands = [
        task["command"]
        for task in tasks
        if re.search(r"\bskills (add|update)\b", task.get("command", ""))
    ]
    assert skills_commands
    assert [c for c in skills_commands if "--global" not in c] == []
