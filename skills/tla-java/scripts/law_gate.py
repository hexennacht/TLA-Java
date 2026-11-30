#!/usr/bin/env python3
"""Agent hook gate for tla-java.

Usage: law_gate.py <plan|edit|stop> [--agent claude|codex|cursor|copilot|gemini|generic]

Modes:
  plan  - before the agent presents a plan. Denies the plan unless it covers every law and
          TLC proves every law of the design.
  edit  - after a file edit. Tracks edited Java files, tells the agent which laws govern
          the edited file, and warns when laws/specs are edited.
  stop  - when the agent tries to finish. Blocks while any law is DEFEATED or UNPROVEN.

The checks are agent-neutral; only the stdin payload and the stdout reply differ per agent
(see AGENTS below). `generic` is the protocol used by the Pi and OpenCode wrappers:
  in : {"cwd","session_id","plan","file_path","new_text"}
  out: {"action": "allow|deny|block|note|warn|ok", "message": "..."}

Reads the hook JSON from stdin. Never crashes the session: unexpected errors allow the
action and print a warning on stderr.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERIFY = HERE / "verify.py"
MAX_STOP_BLOCKS = int(os.environ.get("LAW_GATE_MAX_BLOCKS", "3"))
MAX_REASON = 7000
SKIP_DIRS = {".git", "target", "build", "out", ".gradle", ".idea", "node_modules", ".claude"}
LAW_HEADING = re.compile(r"^#{2,4}\s+(L\d+)\s*[:\-–—]", re.M)
LAW_BLOCK_SPLIT = re.compile(r"(?=^#{2,4}\s+L\d+\s*[:\-–—])", re.M)
LAW_REF = re.compile(r"(?:^|[^A-Za-z0-9])(L\d+)(?=[^0-9]|$)")


def project_root(data: dict) -> Path:
    roots = data.get("workspace_roots") or []
    return Path(data.get("_root") or (roots[0] if roots else None) or data.get("cwd") or ".").resolve()


def vdir(root: Path) -> Path:
    return root / os.environ.get("LAW_VERIFY_DIR", "verification")


def state_path(root: Path) -> Path:
    """Keep transient hook session state out of the user's git working tree."""
    key = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"tla-java-gate-{key}.json"


def _load_state(root: Path) -> dict:
    p = state_path(root)
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return {k: v for k, v in s.items() if isinstance(v, dict) and time.time() - v.get("t", 0) < 86400}


def _save_state(root: Path, s: dict) -> None:
    p = state_path(root)
    try:
        p.write_text(json.dumps(s), encoding="utf-8")
    except OSError:
        pass


def source_files(root: Path, exts: tuple[str, ...], exact_names: tuple[str, ...] = ()):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            if f.endswith(exts) or f in exact_names:
                yield Path(dirpath) / f


def has_java(root: Path) -> bool:
    return next(source_files(root, (".java",)), None) is not None


def has_dirty_java_in_git(root: Path) -> bool:
    try:
        p = subprocess.run(["git", "status", "--porcelain"], cwd=root,
                           capture_output=True, text=True, timeout=5)
        if p.returncode != 0:
            return False
        return any(line.rstrip().endswith(".java") for line in p.stdout.splitlines())
    except (OSError, subprocess.SubprocessError):
        return False


def law_ids(laws_md: Path) -> list[str]:
    return LAW_HEADING.findall(laws_md.read_text(encoding="utf-8"))


def run_verify(root: Path, *flags: str) -> tuple[int, str]:
    cmd = [sys.executable, "-I", str(VERIFY), "--root", str(root), *flags]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=int(os.environ.get("LAW_GATE_TIMEOUT", "850")))
    except subprocess.TimeoutExpired:
        return 2, "verify.py timed out - laws are UNPROVEN. Reduce the model bounds or test size."
    return p.returncode, (p.stdout + ("\n" + p.stderr if p.stderr.strip() else "")).strip()


def clip(text: str) -> str:
    return text if len(text) <= MAX_REASON else text[:MAX_REASON] + "\n...[truncated; run verify.py for full output]"



# --------------------------------------------------------------------------- checks
# Each check returns (kind, message): kind is one of
#   plan: "deny" | "allow" | "skip"     edit: "note" | "skip"
#   stop: "block" | "warn" | "ok" | "skip"

def check_plan(root: Path, plan: str) -> tuple[str, str]:
    laws_md = vdir(root) / "LAWS.md"
    java_related = has_java(root) or re.search(r"\bjava\b|\.java\b|spring|maven|gradle", plan, re.I)
    if not laws_md.is_file():
        if java_related:
            return "deny", (f"No law registry at {laws_md}. Before presenting a Java plan, write the LAWS "
                            "(copy assets/LAWS.template.md), model the plan in verification/spec/*.tla with "
                            "each law as an INVARIANT/PROPERTY, and run verify.py --tla-only until all laws are PROVEN.")
        return "skip", ""  # not a Java plan: nothing to check

    ids = law_ids(laws_md)
    problems = []
    if not ids:
        problems.append(f"{laws_md} contains no laws (headings like '### L1: Name').")
    if not plan.strip():
        problems.append("No plan text was provided, so law coverage cannot be checked. "
                        "Present the plan with a '## Laws' section.")
    else:
        if not re.search(r"^#{1,4}\s*Laws\b", plan, re.M | re.I):
            problems.append("The plan has no '## Laws' section mapping each law to the plan steps that preserve it.")
        cited = set(LAW_REF.findall(plan))
        missing = [i for i in ids if i not in cited]
        unknown = sorted(cited - set(ids), key=lambda x: int(x[1:]))
        if missing:
            problems.append(f"The plan does not address law(s) {missing}. Every law must be mapped to plan steps.")
        if unknown:
            problems.append(f"The plan cites law(s) {unknown} that are not in LAWS.md. Add them to the registry or remove them.")

    code, out = run_verify(root, "--tla-only")
    if code != 0:
        problems.append("TLC did not prove every law of the design:\n" + out)
    if problems:
        return "deny", ("Plan rejected - it is not consistent with the LAWS.\n\n- " + "\n- ".join(problems)
                        + "\n\nA defeated law means the plan is wrong: change the plan (and its TLA+ model), "
                          "not the law. Ask the user if you believe a law itself is wrong.")
    return "allow", f"Plan covers all laws {ids} and TLC proved them on the design model."


def report_is_fresh(root: Path) -> bool:
    rep = vdir(root) / "report.json"
    if not rep.is_file():
        return False
    try:
        r = json.loads(rep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if r.get("mode") != "all" or r.get("errors") or r.get("summary", {}).get("DEFEATED") \
            or r.get("summary", {}).get("UNPROVEN") or not r.get("laws"):
        return False
    mtime = rep.stat().st_mtime
    watched = list(source_files(root, (".java", ".tla", ".cfg", ".kts", ".gradle"), exact_names=("pom.xml",))) \
        + [p for p in (vdir(root) / "LAWS.md",) if p.is_file()]
    return all(p.stat().st_mtime <= mtime for p in watched)


def _update_state(root: Path, session: str, **fields) -> dict:
    s = _load_state(root)
    entry = dict(s.get(session, {}))
    entry.update(fields)
    entry["t"] = time.time()
    s[session] = entry
    _save_state(root, s)
    return entry


def bump(root: Path, session: str, reset: bool = False) -> int:
    n = 0 if reset else _load_state(root).get(session, {}).get("n", 0) + 1
    _update_state(root, session, n=n)
    return n


def mark_java_edited(root: Path, session: str) -> None:
    _update_state(root, session, java_edited=True)


def session_edited_java(root: Path, session: str) -> bool:
    return bool(_load_state(root).get(session, {}).get("java_edited"))


def check_stop(root: Path, session: str) -> tuple[str, str]:
    laws_md = vdir(root) / "LAWS.md"
    if not laws_md.is_file():
        # Only block on missing LAWS.md if Java files were actually edited (not read-only Q&A)
        if has_java(root) and (session_edited_java(root, session) or has_dirty_java_in_git(root)):
            if bump(root, session) > MAX_STOP_BLOCKS:
                return "warn", "UNVERIFIED: Java code edited without verification/LAWS.md."
            return "block", (f"Java code was modified but this project has no {laws_md}. Write the laws, "
                             "the TLA+ model and the law-tests, then run verify.py.")
        return "skip", ""
    if report_is_fresh(root):
        bump(root, session, reset=True)
        return "skip", ""
    code, out = run_verify(root)
    if code == 0:
        bump(root, session, reset=True)
        return "ok", "All laws PROVEN (TLC + law-tests)."
    n = bump(root, session)
    verdict = "DEFEATED - the code or plan has bugs" if code == 1 else "UNPROVEN"
    if n > MAX_STOP_BLOCKS:
        return "warn", (f"UNVERIFIED after {MAX_STOP_BLOCKS} blocked attempts: laws {verdict}. "
                        "Tell the user plainly.\n" + clip(out))
    return "block", clip(
        f"You cannot finish: laws are {verdict} (attempt {n}/{MAX_STOP_BLOCKS}).\n\n" + out
        + "\n\nFix the code (or the plan + TLA+ model) so every law holds. Do not weaken, skip or "
          "delete laws or law-tests. If a law itself seems wrong, stop and ask the user.")


def check_edit(root: Path, session: str, files: list[str], new_text: str) -> tuple[str, str]:
    laws_md = vdir(root) / "LAWS.md"
    notes = []
    for fp in files:
        p = Path(fp) if Path(fp).is_absolute() else root / fp
        try:
            rel = p.resolve().relative_to(root)
        except ValueError:
            rel = p
        if p.name == "LAWS.md" or (p.suffix in (".tla", ".cfg") and "verification" in p.parts):
            notes.append(f"You edited {rel}, which is part of the LAWS/PROOF. Changing what a law says, removing a "
                         "law, or removing it from INVARIANT/PROPERTY needs the user's explicit approval. Refining "
                         "the model to match the code's real atomicity is fine; making it MORE atomic to hide a race is not.")
        if p.suffix == ".java":
            mark_java_edited(root, session)
            if laws_md.is_file():
                governing = []
                for block in LAW_BLOCK_SPLIT.split(laws_md.read_text(encoding="utf-8")):
                    m = LAW_HEADING.match(block)
                    if not m:
                        continue
                    code = re.search(r"^\s*[-*]\s*\*{0,2}Code\*{0,2}\s*:\s*(.*)$", block, re.M | re.I)
                    if code and any(c.strip().strip("`") and (p.name in c or str(rel).endswith(
                            c.strip().strip("`").split(":")[0].split("#")[0])) for c in code.group(1).split(",")):
                        governing.append(m.group(1))
                if governing:
                    notes.append(f"{rel} is governed by law(s) {governing}. The stop gate will re-verify them.")
    if re.search(r"@Disabled|@Ignore|assumeTrue\(false", new_text) and re.search(r"law_L\d+", new_text):
        notes.append("Disabling a law-test does not prove the law; it will count as UNPROVEN.")
    return ("note", " ".join(notes)) if notes else ("skip", "")


# --------------------------------------------------------------------------- agent adapters

def _read(path: str | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return ""


def _patch_files(patch: str) -> tuple[list[str], str]:
    """Codex apply_patch: file paths from '*** Update/Add File:' lines, new text from '+' lines."""
    files = re.findall(r"^\*\*\* (?:Update|Add) File: (.+?)\s*$", patch, re.M)
    files += re.findall(r"^\*\*\* Move to: (.+?)\s*$", patch, re.M)
    added = "\n".join(l[1:] for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++"))
    return files, added


def _tool_args(data: dict) -> dict:
    ti = data.get("tool_input")
    if isinstance(ti, dict):
        return ti
    ta = data.get("toolArgs")
    if isinstance(ta, str):
        try:
            ta = json.loads(ta)
        except ValueError:
            ta = {}
    return ta if isinstance(ta, dict) else {}


def normalize(agent: str, data: dict) -> dict:
    """Map an agent's hook payload to {root, session, plan, files, new_text}."""
    env_root = {"claude": "CLAUDE_PROJECT_DIR", "codex": "CLAUDE_PROJECT_DIR", "gemini": "GEMINI_PROJECT_DIR",
                "cursor": "CURSOR_PROJECT_DIR"}.get(agent)
    data = dict(data)
    if env_root and os.environ.get(env_root):
        data["_root"] = os.environ[env_root]
    root = project_root(data)
    session = str(data.get("session_id") or data.get("sessionId") or data.get("conversation_id") or "default")
    ti = _tool_args(data)
    plan = ""
    files: list[str] = []
    new_text = ""
    if agent == "generic":
        plan, new_text = data.get("plan") or "", data.get("new_text") or ""
        files = [data["file_path"]] if data.get("file_path") else []
    elif agent == "codex":
        files, new_text = _patch_files(ti.get("command") or ti.get("patch") or "")
        if not files and (ti.get("file_path") or ti.get("path")):
            files = [ti.get("file_path") or ti.get("path")]
            new_text = (ti.get("content") or "") + (ti.get("new_string") or "")
    elif agent == "cursor":
        if data.get("file_path"):
            files = [data["file_path"]]
        new_text = "\n".join(e.get("new_string") or "" for e in data.get("edits") or [] if isinstance(e, dict))
    else:  # claude, gemini, copilot
        plan = ti.get("plan") or ""
        if not plan.strip() and ti.get("planFilePath"):
            plan = _read(ti["planFilePath"])
        if not plan.strip() and ti.get("plan_filename"):  # Gemini CLI exit_plan_mode
            fn = ti["plan_filename"]
            plan = _read(fn if os.path.isabs(fn) else os.path.join(os.environ.get("GEMINI_PLANS_DIR", ""), fn))
        fp = ti.get("file_path") or ti.get("filePath") or ti.get("path") or ti.get("fileName")
        if fp:
            files = [fp]
        new_text = "\n".join([ti.get("content") or "", ti.get("new_string") or "", ti.get("file_text") or ""]
                             + [e.get("new_string") or "" for e in ti.get("edits") or [] if isinstance(e, dict)])
    return {"root": root, "session": session, "plan": plan, "files": files, "new_text": new_text, "raw": data}


def tag(msg: str) -> str:
    return "[tla-java] " + msg


def reply(agent: str, mode: str, kind: str, msg: str, raw: dict) -> dict | None:
    """Render a check result in the agent's hook output protocol (None = print nothing)."""
    if agent == "generic":
        return {"action": kind if kind != "skip" else "allow", "message": tag(msg) if msg else ""}
    if agent in ("claude", "codex"):
        if mode == "plan" and kind == "deny":
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": clip(tag(msg))}}
        if mode == "plan" and kind == "allow":
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": tag(msg)}}
        if kind == "note":
            return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": tag(msg)}}
        if kind == "block":
            return {"decision": "block", "reason": tag(msg)}
        if kind in ("warn", "ok"):
            return {"systemMessage": tag(msg)}
        return None
    if agent == "gemini":  # stdout must be JSON only
        if kind in ("deny", "block"):
            return {"decision": "deny", "reason": clip(tag(msg))}
        if kind == "note":
            return {"hookSpecificOutput": {"additionalContext": tag(msg)}}
        if kind in ("warn", "ok"):
            return {"systemMessage": tag(msg)}
        return {}
    if agent == "copilot":
        if kind == "note":
            return {"additionalContext": tag(msg)}
        if kind == "block":
            return {"decision": "block", "reason": tag(msg)}
        if kind == "deny":
            return {"permissionDecision": "deny", "permissionDecisionReason": clip(tag(msg))}
        return {}
    if agent == "cursor":
        # afterFileEdit output does not reach the model; stop can only add a follow-up message,
        # and Cursor sends it only when the agent loop completed normally.
        if kind == "block" and raw.get("status", "completed") == "completed":
            return {"followup_message": tag(msg)}
        if kind in ("warn", "ok", "note") and msg:
            print(tag(msg), file=sys.stderr)
        return {}
    return None


AGENTS = ("claude", "codex", "cursor", "copilot", "gemini", "generic")


def main() -> int:
    args = sys.argv[1:]
    mode = args[0] if args else ""
    agent = "claude"
    if "--agent" in args:
        i = args.index("--agent")
        agent = args[i + 1] if i + 1 < len(args) else ""
    if agent not in AGENTS:
        print(f"law_gate.py: unknown agent {agent!r} (expected one of {', '.join(AGENTS)})", file=sys.stderr)
        return 0
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    try:
        n = normalize(agent, data)
        if mode == "plan":
            kind, msg = check_plan(n["root"], n["plan"])
        elif mode == "stop":
            kind, msg = check_stop(n["root"], n["session"])
        elif mode == "edit":
            kind, msg = check_edit(n["root"], n["session"], n["files"], n["new_text"])
        else:
            print(f"law_gate.py: unknown mode {mode!r}", file=sys.stderr)
            return 0
        out = reply(agent, mode, kind, msg, n["raw"])
        if out is not None:
            print(json.dumps(out))
    except Exception as e:  # noqa: BLE001 - a broken gate must not wedge the session
        print(f"law_gate.py internal error ({mode}): {e}", file=sys.stderr)
        if agent == "gemini":
            print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
