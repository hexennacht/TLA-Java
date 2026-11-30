#!/usr/bin/env python3
"""Install the tla-java gates into a Claude Code settings.json, so they run in
EVERY session (not only after the skill is invoked).

Usage:
  install_hooks.py --project DIR      # writes DIR/.claude/settings.json (portable, team-shareable)
  install_hooks.py --user             # writes ~/.claude/settings.json (all your projects)
  install_hooks.py ... --uninstall    # removes only the hooks this script added

Existing settings and other hooks are preserved. A backup is written next to the file.
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

GATE = Path(__file__).resolve().parent / "law_gate.py"


def _is_our_hook(cmd: str) -> bool:
    return ("tla-java" in cmd or "java-law-verification" in cmd) and "law_gate.py" in cmd


def portable_cmd(mode: str) -> str:
    warn = '; echo "law_gate.py not found" >&2' if mode != "edit" else ""
    return (
        'for c in "${CLAUDE_PROJECT_DIR:-}/.claude/skills/tla-java" '
        '"$HOME/.claude/skills/tla-java"; do '
        f'[ -f "$c/scripts/law_gate.py" ] && exec python3 -I "$c/scripts/law_gate.py" {mode}; '
        f'done{warn}; exit 0'
    )


def direct_cmd(mode: str) -> str:
    return f'python3 -I "{GATE}" {mode}'


def wanted_hooks(portable: bool) -> dict:
    cmd = portable_cmd if portable else direct_cmd
    return {
        "PreToolUse": [{"matcher": "ExitPlanMode", "hooks": [{"type": "command", "command": cmd("plan"), "timeout": 600}]}],
        "PostToolUse": [{"matcher": "Write|Edit|MultiEdit", "hooks": [{"type": "command", "command": cmd("edit"), "timeout": 30}]}],
        "Stop": [{"hooks": [{"type": "command", "command": cmd("stop"), "timeout": 900}]}],
    }


def strip(settings: dict) -> dict:
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        groups = []
        for g in hooks[event]:
            g = dict(g, hooks=[h for h in g.get("hooks", []) if not _is_our_hook(h.get("command", ""))])
            if g["hooks"]:
                groups.append(g)
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def main() -> int:
    ap = argparse.ArgumentParser()
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--project", metavar="DIR")
    where.add_argument("--user", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args()

    path = (Path.home() / ".claude" if a.user else Path(a.project).resolve() / ".claude") / "settings.json"
    settings = {}
    if path.is_file():
        settings = json.loads(path.read_text(encoding="utf-8") or "{}")
        shutil.copy2(path, path.with_name(f"settings.json.bak-{int(time.time())}"))
    settings = strip(settings)
    if not a.uninstall:
        hooks = settings.setdefault("hooks", {})
        for event, groups in wanted_hooks(portable=bool(a.project)).items():
            hooks.setdefault(event, []).extend(groups)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(("Removed" if a.uninstall else "Installed") + f" tla-java hooks in {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
