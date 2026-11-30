#!/usr/bin/env python3
"""Install the tla-java gates into a coding agent's hook configuration, so they run in
EVERY session of that agent.

Usage:
  install_hooks.py --agent AGENT --project DIR   project config (team-shareable)
  install_hooks.py --agent AGENT --user          user config (all your projects)
  install_hooks.py ... --uninstall               remove only what this script added

AGENT is one of: claude, codex, cursor, copilot, gemini, pi, opencode (default: claude).

| agent    | file written (project / user)                                  | gates            |
|----------|----------------------------------------------------------------|------------------|
| claude   | .claude/settings.json / ~/.claude/settings.json                 | plan, edit, stop |
| codex    | .codex/hooks.json / ~/.codex/hooks.json                         | edit, stop       |
| cursor   | .cursor/hooks.json / ~/.cursor/hooks.json                       | edit*, stop      |
| copilot  | .github/hooks/tla-java.json / ~/.copilot/hooks/tla-java.json    | edit, stop       |
| gemini   | .gemini/settings.json / ~/.gemini/settings.json                 | plan, edit, stop |
| pi       | .pi/extensions/tla-java.ts / ~/.pi/agent/extensions/tla-java.ts | edit, stop       |
| opencode | .opencode/plugins/tla-java.ts / ~/.config/opencode/plugins/...  | edit, stop**     |

 * Cursor's afterFileEdit output does not reach the model; it only records the edit.
** OpenCode cannot block a stop; the plugin sends a follow-up prompt when the session goes idle.

Existing settings and other hooks are preserved. A backup is written next to a merged file.
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AGENTS = ("claude", "codex", "cursor", "copilot", "gemini", "pi", "opencode")


def _is_our_hook(cmd: str) -> bool:
    return ("tla-java" in cmd or "java-law-verification" in cmd) and "law_gate.py" in cmd


def gate_cmd(mode: str, agent: str) -> str:
    """Shell command that finds the installed skill and runs law_gate.py for this agent."""
    proj = '${CLAUDE_PROJECT_DIR:-${GEMINI_PROJECT_DIR:-$PWD}}'
    cands = [f"{proj}/.agents/skills/tla-java", f"{proj}/.claude/skills/tla-java",
             "$HOME/.agents/skills/tla-java", "$HOME/.claude/skills/tla-java"]
    flag = "" if agent == "claude" else f" --agent {agent}"
    if agent == "gemini":
        missing = "echo '{}'"          # Gemini CLI wants JSON on stdout
    elif mode == "edit":
        missing = "true"
    else:
        missing = 'echo "tla-java: law_gate.py not found" >&2'
    loop = " ".join(f'"{c}"' for c in cands)
    return (f'for c in {loop}; do [ -f "$c/scripts/law_gate.py" ] && '
            f'exec python3 -I "$c/scripts/law_gate.py" {mode}{flag}; done; {missing}; exit 0')


def grouped(event_specs: list[tuple[str, str | None, str, dict]], agent: str) -> dict:
    """Claude/Codex/Gemini layout: {event: [{matcher?, hooks: [{type, command, ...}]}]}."""
    out: dict = {}
    for event, matcher, mode, extra in event_specs:
        group: dict = {"hooks": [{"type": "command", "command": gate_cmd(mode, agent), **extra}]}
        if matcher:
            group = {"matcher": matcher, **group}
        out.setdefault(event, []).append(group)
    return out


def wanted(agent: str) -> dict:
    if agent == "claude":
        return grouped([("PreToolUse", "ExitPlanMode", "plan", {"timeout": 600}),
                        ("PostToolUse", "Write|Edit|MultiEdit", "edit", {"timeout": 30}),
                        ("Stop", None, "stop", {"timeout": 900})], agent)
    if agent == "codex":  # no plan event in Codex; plans are not tool calls
        return grouped([("PostToolUse", "apply_patch|Write|Edit", "edit", {"timeout": 30}),
                        ("Stop", None, "stop", {"timeout": 900})], agent)
    if agent == "gemini":  # timeouts are in milliseconds
        return grouped([("BeforeTool", "exit_plan_mode", "plan", {"timeout": 600000}),
                        ("AfterTool", "write_file|replace", "edit", {"timeout": 30000}),
                        ("AfterAgent", None, "stop", {"timeout": 900000})], agent)
    if agent == "cursor":
        return {"afterFileEdit": [{"command": gate_cmd("edit", agent)}],
                "stop": [{"command": gate_cmd("stop", agent), "loop_limit": 3}]}
    if agent == "copilot":
        return {"postToolUse": [{"type": "command", "matcher": "edit|create", "bash": gate_cmd("edit", agent),
                                 "timeoutSec": 30}],
                "agentStop": [{"type": "command", "bash": gate_cmd("stop", agent), "timeoutSec": 900}]}
    raise ValueError(agent)


def config_path(agent: str, user: bool, project: Path) -> Path:
    home = Path.home()
    return {
        "claude": (home if user else project) / ".claude" / "settings.json",
        "codex": (home if user else project) / ".codex" / "hooks.json",
        "gemini": (home if user else project) / ".gemini" / "settings.json",
        "cursor": (home if user else project) / ".cursor" / "hooks.json",
        "copilot": (home / ".copilot" / "hooks" if user else project / ".github" / "hooks") / "tla-java.json",
        "pi": (home / ".pi" / "agent" if user else project / ".pi") / "extensions" / "tla-java.ts",
        "opencode": (home / ".config" / "opencode" if user else project / ".opencode") / "plugins" / "tla-java.ts",
    }[agent]


def strip_grouped(hooks: dict) -> dict:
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
    return hooks


def strip_flat(hooks: dict) -> dict:
    for event in list(hooks):
        kept = [h for h in hooks[event] if not _is_our_hook(h.get("command", "") + h.get("bash", ""))]
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    return hooks


def merge_json(path: Path, agent: str, uninstall: bool) -> None:
    data: dict = {}
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
        shutil.copy2(path, path.with_name(f"{path.name}.bak-{int(time.time())}"))
    flat = agent == "cursor"
    hooks = data.get("hooks", {})
    hooks = strip_flat(hooks) if flat else strip_grouped(hooks)
    if not uninstall:
        for event, items in wanted(agent).items():
            hooks.setdefault(event, []).extend(items)
        if flat:
            data.setdefault("version", 1)
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def write_own_file(path: Path, agent: str, uninstall: bool, opencode_v1: bool) -> None:
    if uninstall:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if agent == "copilot":
        path.write_text(json.dumps({"version": 1, "hooks": wanted(agent)}, indent=2) + "\n", encoding="utf-8")
        return
    src = {"pi": SKILL_DIR / "assets" / "agents" / "pi" / "tla-java.ts",
           "opencode": SKILL_DIR / "assets" / "agents" / "opencode" /
           ("tla-java.v1.ts" if opencode_v1 else "tla-java.ts")}[agent]
    shutil.copyfile(src, path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--project", metavar="DIR")
    where.add_argument("--user", action="store_true")
    ap.add_argument("--agent", default="claude", choices=AGENTS)
    ap.add_argument("--opencode-v1", action="store_true", help="write the OpenCode 1.x plugin instead of 2.x")
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args()

    path = config_path(a.agent, a.user, Path(a.project or ".").resolve())
    if a.agent in ("copilot", "pi", "opencode"):
        write_own_file(path, a.agent, a.uninstall, a.opencode_v1)
    else:
        merge_json(path, a.agent, a.uninstall)
    print(("Removed" if a.uninstall else "Installed") + f" tla-java {a.agent} hooks in {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
