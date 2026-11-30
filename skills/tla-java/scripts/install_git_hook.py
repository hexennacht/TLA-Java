#!/usr/bin/env python3
"""Install (or remove) the agent-neutral tla-java git pre-push gate.

The hook runs verify.py before every `git push`. It blocks the push when a law is
DEFEATED, and also when a law is UNPROVEN (set TLA_JAVA_ALLOW_UNPROVEN=1 to allow
UNPROVEN). It does nothing in repositories without verification/LAWS.md. It works no
matter which agent, or which human, wrote the code.

Usage:
  install_git_hook.py [--repo DIR]              install into DIR (default: current directory)
  install_git_hook.py [--repo DIR] --uninstall  remove it and restore a chained hook

An existing pre-push hook is kept: it is renamed to pre-push.local and still runs first.
Note: `git push --no-verify` skips all pre-push hooks. Use the CI workflow as the hard gate.
"""
from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
from pathlib import Path

MARK = "# tla-java pre-push gate"
SKILL_DIR = Path(__file__).resolve().parent.parent

HOOK = r"""#!/bin/sh
{mark} (installed by tla-java/scripts/install_git_hook.py)
# Blocks the push when a law in verification/LAWS.md is DEFEATED or UNPROVEN.
# TLA_JAVA_ALLOW_UNPROVEN=1 allows UNPROVEN laws. TLA_JAVA_SKIP=1 skips the gate (it says so).
input=$(cat)
hook_dir=$(cd "$(dirname "$0")" && pwd)
if [ -x "$hook_dir/pre-push.local" ]; then
  printf '%s\n' "$input" | "$hook_dir/pre-push.local" "$@" || exit $?
fi
root=$(git rev-parse --show-toplevel) || exit 1
[ -f "$root/verification/LAWS.md" ] || exit 0
if [ "${{TLA_JAVA_SKIP:-}}" = "1" ]; then
  echo "tla-java: TLA_JAVA_SKIP=1 - the laws were NOT verified for this push." >&2
  exit 0
fi
verify=""
for c in "{skill_dir}" "$root"/.*/skills/tla-java "$root"/.*/skill/tla-java "$HOME"/.*/skills/tla-java \
         "$HOME"/.*/agent/skills/tla-java "$HOME"/.config/*/skills/tla-java "$HOME"/.config/*/skill/tla-java; do
  if [ -f "$c/scripts/verify.py" ]; then verify="$c/scripts/verify.py"; break; fi
done
if [ -z "$verify" ]; then
  echo "tla-java: verify.py not found. Install the skill: npx github:hexennacht/TLA-Java" >&2
  exit 1
fi
py=python3
command -v python3 >/dev/null 2>&1 || py=python
echo "tla-java: verifying the laws before push..." >&2
"$py" -I "$verify" --root "$root"
rc=$?
if [ $rc -eq 0 ]; then exit 0; fi
if [ $rc -eq 2 ] && [ "${{TLA_JAVA_ALLOW_UNPROVEN:-}}" = "1" ]; then
  echo "tla-java: some laws are UNPROVEN; push allowed because TLA_JAVA_ALLOW_UNPROVEN=1." >&2
  exit 0
fi
if [ $rc -eq 1 ]; then
  echo "tla-java: push blocked - a law is DEFEATED, so the code or the plan has a bug." >&2
else
  echo "tla-java: push blocked - a law is UNPROVEN (or a tool failed)." >&2
fi
exit 1
"""


def hooks_dir(repo: Path) -> Path:
    out = subprocess.run(["git", "rev-parse", "--git-path", "hooks"], cwd=repo,
                         capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"{repo} is not a git repository")
    p = Path(out.stdout.strip())
    return p if p.is_absolute() else (repo / p).resolve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args()
    repo = Path(a.repo).resolve()
    hdir = hooks_dir(repo)
    hook, local = hdir / "pre-push", hdir / "pre-push.local"
    ours = hook.is_file() and MARK in hook.read_text(encoding="utf-8", errors="replace")

    if a.uninstall:
        if ours:
            hook.unlink()
            if local.is_file():
                local.rename(hook)
            print(f"Removed the tla-java pre-push gate from {hdir}")
        else:
            print("No tla-java pre-push gate found.")
        return 0

    hdir.mkdir(parents=True, exist_ok=True)
    if hook.is_file() and not ours:
        if local.exists():
            sys.exit(f"Both {hook} and {local} exist. Merge them by hand first.")
        hook.rename(local)
        print(f"Kept your existing hook as {local}; it still runs first.")
    hook.write_text(HOOK.format(mark=MARK, skill_dir=SKILL_DIR), encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Installed the tla-java pre-push gate in {hook}")
    if os.name == "nt":
        print("Windows: Git for Windows runs this hook with its bundled sh.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
