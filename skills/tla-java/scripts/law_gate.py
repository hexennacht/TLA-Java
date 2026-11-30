#!/usr/bin/env python3
"""Claude Code hook gate for tla-java.

Modes (first argument):
  plan  - PreToolUse on ExitPlanMode. Denies the plan unless it covers every law and
          TLC proves every law of the design.
  stop  - Stop hook. Blocks finishing while any law is DEFEATED or UNPROVEN on the code.
  edit  - PostToolUse on Write/Edit/MultiEdit. Tracks edited Java files, tells Claude
          which laws govern the edited file, and warns when laws/specs are edited.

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


def emit(obj: dict) -> None:
    print(json.dumps(obj))


def project_root(data: dict) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()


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


# --------------------------------------------------------------------------- plan

def gate_plan(data: dict) -> None:
    root = project_root(data)
    ti = data.get("tool_input") or {}
    plan = ti.get("plan") or ""
    # Claude Code writes the plan to a file and passes its path; read it when the text is empty
    if not plan.strip() and ti.get("planFilePath"):
        try:
            plan = Path(ti["planFilePath"]).read_text(encoding="utf-8")
        except OSError:
            plan = ""
    laws_md = vdir(root) / "LAWS.md"
    java_related = has_java(root) or re.search(r"\bjava\b|\.java\b|spring|maven|gradle", plan, re.I)

    def deny(reason: str) -> None:
        emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                     "permissionDecisionReason": clip("[tla-java] " + reason)}})

    if not laws_md.is_file():
        if java_related:
            deny(f"No law registry at {laws_md}. Before presenting a Java plan, write the LAWS "
                 "(copy assets/LAWS.template.md), model the plan in verification/spec/*.tla with "
                 "each law as an INVARIANT/PROPERTY, and run verify.py --tla-only until all laws are PROVEN.")
        return  # not a Java plan: nothing to check

    ids = law_ids(laws_md)
    problems = []
    if not ids:
        problems.append(f"{laws_md} contains no laws (headings like '### L1: Name').")
    if not plan.strip():
        problems.append("No plan text was provided (neither tool_input.plan nor a readable planFilePath), "
                        "so law coverage cannot be checked. Present the plan with a '## Laws' section.")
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
        deny("Plan rejected - it is not consistent with the LAWS.\n\n- " + "\n- ".join(problems)
             + "\n\nA defeated law means the plan is wrong: change the plan (and its TLA+ model), "
               "not the law. Ask the user if you believe a law itself is wrong.")
        return
    emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                 "additionalContext": "[tla-java] Plan covers all laws "
                                 f"{ids} and TLC proved them on the design model."}})


# --------------------------------------------------------------------------- stop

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


def bump(root: Path, session: str, reset: bool = False) -> int:
    s = _load_state(root)
    entry = dict(s.get(session, {}))
    n = 0 if reset else entry.get("n", 0) + 1
    entry["n"] = n
    entry["t"] = time.time()
    s[session] = entry
    _save_state(root, s)
    return n


def mark_java_edited(root: Path, session: str) -> None:
    s = _load_state(root)
    entry = dict(s.get(session, {}))
    entry["java_edited"] = True
    entry["t"] = time.time()
    s[session] = entry
    _save_state(root, s)


def session_edited_java(root: Path, session: str) -> bool:
    s = _load_state(root)
    return bool(s.get(session, {}).get("java_edited"))


def gate_stop(data: dict) -> None:
    root = project_root(data)
    session = str(data.get("session_id", "default"))
    laws_md = vdir(root) / "LAWS.md"
    if not laws_md.is_file():
        # Only block on missing LAWS.md if Java files were actually edited (not read-only Q&A)
        if has_java(root) and (session_edited_java(root, session) or has_dirty_java_in_git(root)):
            n = bump(root, session)
            if n > MAX_STOP_BLOCKS:
                emit({"systemMessage": "[tla-java] UNVERIFIED: Java code edited without verification/LAWS.md."})
                return
            emit({"decision": "block", "reason": "[tla-java] Java code was modified but this project has no "
                  f"{laws_md}. Write the laws, the TLA+ model and the law-tests, then run verify.py."})
        return
    if report_is_fresh(root):
        bump(root, session, reset=True)
        return
    code, out = run_verify(root)
    if code == 0:
        bump(root, session, reset=True)
        emit({"systemMessage": "[tla-java] All laws PROVEN (TLC + law-tests)."})
        return
    n = bump(root, session)
    verdict = "DEFEATED - the code or plan has bugs" if code == 1 else "UNPROVEN"
    if n > MAX_STOP_BLOCKS:
        emit({"systemMessage": f"[tla-java] UNVERIFIED after {MAX_STOP_BLOCKS} blocked attempts: "
              f"laws {verdict}. Tell the user plainly.\n" + clip(out)})
        return
    emit({"decision": "block", "reason": clip(
        f"[tla-java] You cannot finish: laws are {verdict} (attempt {n}/{MAX_STOP_BLOCKS}).\n\n"
        + out + "\n\nFix the code (or the plan + TLA+ model) so every law holds. Do not weaken, skip or "
        "delete laws or law-tests. If a law itself seems wrong, stop and ask the user.")})


# --------------------------------------------------------------------------- edit

def _extract_new_text(ti: dict) -> str:
    parts = [ti.get("content") or "", ti.get("new_string") or ""]
    for edit in (ti.get("edits") or []):
        if isinstance(edit, dict):
            parts.append(edit.get("new_string") or "")
    return "\n".join(parts)


def gate_edit(data: dict) -> None:
    root = project_root(data)
    session = str(data.get("session_id", "default"))
    ti = data.get("tool_input") or {}
    fp = ti.get("file_path") or ti.get("path") or ""
    if not fp:
        return
    p = Path(fp)
    laws_md = vdir(root) / "LAWS.md"
    notes = []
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
            text = laws_md.read_text(encoding="utf-8")
            governing = []
            for block in LAW_BLOCK_SPLIT.split(text):
                m = LAW_HEADING.match(block)
                if not m:
                    continue
                code = re.search(r"^\s*[-*]\s*\*{0,2}Code\*{0,2}\s*:\s*(.*)$", block, re.M | re.I)
                if code and any(c.strip().strip("`") and (p.name in c or str(rel).endswith(c.strip().strip("`").split(":")[0].split("#")[0]))
                                for c in code.group(1).split(",")):
                    governing.append(m.group(1))
            if governing:
                notes.append(f"{rel} is governed by law(s) {governing}. The Stop hook will re-verify them.")
        new = _extract_new_text(ti)
        if re.search(r"@Disabled|@Ignore|assumeTrue\(false", new) and re.search(r"law_L\d+", new):
            notes.append("Disabling a law-test does not prove the law; it will count as UNPROVEN.")
    if notes:
        emit({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                     "additionalContext": "[tla-java] " + " ".join(notes)}})


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    try:
        {"plan": gate_plan, "stop": gate_stop, "edit": gate_edit}[mode](data)
    except KeyError:
        print(f"law_gate.py: unknown mode {mode!r}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - a broken gate must not wedge the session
        print(f"law_gate.py internal error ({mode}): {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
