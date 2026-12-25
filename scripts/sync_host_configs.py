#!/usr/bin/env python3
"""Copy this repo's harness and editor configs over the host's global ones.

Prints a diff; writes only with --confirm=yes. The copying is done by sync_files.sh.
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys

_REPO = pathlib.Path(__file__).resolve().parents[1]
_HOME = pathlib.Path.home()

# Name -> (repo directory, host directory, files relative to both).
_CONFIGS = {
    "claude": (
        _REPO / ".claude",
        _HOME / ".claude",
        ["settings.json"],
    ),
    "opencode": (
        _REPO / ".opencode",
        _HOME / ".config/opencode",
        [
            "opencode.jsonc",
            "cli.json",
            "opencode-notifier.json",
            "plugins/load-mcp-json.js",
            "schemas/claude-mcp.schema.json",
        ],
    ),
    "antigravity": (
        _REPO / ".gemini",
        _HOME / ".gemini",
        [
            "config/skills.json",
            "config/hooks.json",
            "config/notify_hook.py",
            "antigravity-cli/settings.json",
        ],
    ),
    "vscode": (
        _REPO / ".vscode",
        _HOME / "Library/Application Support/Code/User",
        ["settings.json", "tasks.json", "keybindings.json"],
    ),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("configs", nargs="+", choices=_CONFIGS)
    parser.add_argument("--confirm", default="no", help="'yes' to write the files")
    args = parser.parse_args()

    pairs: list[pathlib.Path] = []
    for name in args.configs:
        source, destination, files = _CONFIGS[name]
        for file in files:
            pairs += [source / file, destination / file]
    command = ["bash", _REPO / "scripts/sync_files.sh", f"--confirm={args.confirm}"]
    return subprocess.run([*command, *pairs]).returncode


if __name__ == "__main__":
    sys.exit(main())
