#!/usr/bin/env python3
"""Verify a Java project against its LAWS.

Layer 1: TLC model-checks verification/spec/*.tla against the laws' TLA+ operators.
Layer 2: law-tests (JUnit, names containing L<n>) run on the real Java code.

Every result is mapped back to a law ID. Writes verification/report.json.

Exit codes: 0 = all laws PROVEN, 1 = at least one law DEFEATED,
            2 = no law defeated but at least one UNPROVEN (or tool failure).

Usage: verify.py [--root DIR] [--tla-only | --java-only] [--json]
       verify.py [--root DIR] --approve "Your Name"     (a person, at a terminal)
       verify.py [--root DIR] --approval-status
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

TLA_JAR_URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
LOCAL_TLA_CANDIDATES = (
    Path("/usr/local/share/tla2tools.jar"),
    Path("/opt/homebrew/share/tla2tools.jar"),
    Path("/usr/share/java/tla2tools.jar"),
)
VALID_KINDS = {"invariant", "property", "contract"}
LAW_ID_RE = re.compile(r"(?:^|[^A-Za-z0-9])(L\d+)(?=[^0-9]|$)")
HEADING_RE = re.compile(r"^#{2,4}\s+(L\d+)\s*[:\-–—]\s*(.+?)\s*$")
FIELD_RE = re.compile(r"^\s*[-*]\s*\*{0,2}([A-Za-z+ ]+?)\*{0,2}\s*:\s*(.*)$")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
PLUSCAL_RE = re.compile(r"--(?:fair\s+)?algorithm\b")
DISTINCT_STATES_RE = re.compile(r"(\d[\d,]*)\s+states generated,\s+(\d[\d,]*)\s+distinct states found")
DIAMETER_RE = re.compile(r"The depth of the complete state graph search is (\d+)\.")


# --------------------------------------------------------------------------- laws

def parse_laws(laws_md: Path) -> list[dict]:
    """Parse LAWS.md. Each law starts with '### L<n>: Name' followed by '- Field: value' lines."""
    laws: list[dict] = []
    cur: dict | None = None
    for line in laws_md.read_text(encoding="utf-8").splitlines():
        m = HEADING_RE.match(line)
        if m:
            cur = {"id": m.group(1), "name": m.group(2), "statement": "", "kind": "invariant",
                   "tla": [], "tla_none": False, "java": "", "code": []}
            laws.append(cur)
            continue
        if line.startswith("#"):
            cur = None
            continue
        if cur is None:
            continue
        f = FIELD_RE.match(line)
        if not f:
            continue
        key, val = f.group(1).strip().lower(), f.group(2).strip()
        if key == "statement":
            cur["statement"] = val
        elif key == "kind":
            kind = val.strip("`").lower()
            if kind not in VALID_KINDS:
                raise ValueError(f"{laws_md}: {cur['id']} has invalid Kind {kind!r} (expected one of {sorted(VALID_KINDS)})")
            cur["kind"] = kind
        elif key in ("tla+", "tla"):
            cleaned = val.strip("`").lower()
            if cleaned in ("none", "n/a"):
                cur["tla"] = []
                cur["tla_none"] = True
            elif cleaned not in ("", "-"):
                cur["tla"] = IDENT_RE.findall(val.replace("`", ""))
                cur["tla_none"] = False
        elif key == "java":
            cur["java"] = val.strip("`")
        elif key == "code":
            cur["code"] = [c.strip().strip("`") for c in val.split(",") if c.strip()]
    ids = [l["id"] for l in laws]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise ValueError(f"duplicate law IDs in {laws_md}: {sorted(dup)}")
    missing_stmt = [l["id"] for l in laws if not l["statement"]]
    if missing_stmt:
        raise ValueError(f"laws missing Statement in {laws_md}: {missing_stmt}")
    return laws


# --------------------------------------------------------------------------- TLC

def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_jar_checksum(path: Path) -> bool:
    expected = os.environ.get("TLA2TOOLS_SHA256", "").strip().lower()
    if not expected:
        return True
    actual = _sha256_file(path)
    if actual != expected:
        print(f"[verify] tla2tools.jar SHA-256 mismatch: expected {expected}, got {actual}", file=sys.stderr)
        return False
    return True


def find_tla_jar() -> Path | None:
    env = os.environ.get("TLA2TOOLS_JAR")
    if env and Path(env).is_file():
        p = Path(env)
        return p if _verify_jar_checksum(p) else None
    for cand in LOCAL_TLA_CANDIDATES:
        if cand.is_file() and cand.stat().st_size > 1_000_000 and _verify_jar_checksum(cand):
            return cand
    cache = Path.home() / ".cache" / "tla" / "tla2tools.jar"
    if cache.is_file() and cache.stat().st_size > 1_000_000:
        return cache if _verify_jar_checksum(cache) else None
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".part")
    try:
        with urllib.request.urlopen(TLA_JAR_URL, timeout=120) as r, open(tmp, "wb") as out:
            shutil.copyfileobj(r, out)
        if not _verify_jar_checksum(tmp):
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(cache)
        return cache
    except Exception as e:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        print(f"[verify] could not download tla2tools.jar: {e}", file=sys.stderr)
        return None


def parse_cfg(cfg: Path) -> dict[str, list[str]]:
    """Return {'INVARIANT': [...], 'PROPERTY': [...]} from a TLC .cfg file."""
    out = {"INVARIANT": [], "PROPERTY": []}
    section = None
    text = re.sub(r"\\\*.*", "", cfg.read_text(encoding="utf-8"))
    text = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
    for tok in text.split():
        up = tok.upper()
        if up in ("INVARIANT", "INVARIANTS"):
            section = "INVARIANT"
        elif up in ("PROPERTY", "PROPERTIES"):
            section = "PROPERTY"
        elif up in ("CONSTANT", "CONSTANTS", "INIT", "NEXT", "SPECIFICATION", "SYMMETRY",
                    "VIEW", "CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT",
                    "ACTION_CONSTRAINTS", "CHECK_DEADLOCK", "POSTCONDITION", "ALIAS"):
            section = None
        elif section and IDENT_RE.fullmatch(tok):
            out[section].append(tok)
    return out


def parse_tlc_stats(out: str) -> dict:
    stats: dict = {}
    m = DISTINCT_STATES_RE.search(out)
    if m:
        stats["states_generated"] = int(m.group(1).replace(",", ""))
        stats["distinct_states"] = int(m.group(2).replace(",", ""))
    d = DIAMETER_RE.search(out)
    if d:
        stats["diameter"] = int(d.group(1))
    return stats


def run_tlc(jar: Path, tla: Path, cfg: Path, timeout: int) -> tuple[str, str]:
    """Run TLC. Returns (raw_output, outcome) where outcome in ok|violation|error|timeout."""
    cmd = ["java", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC", "-workers", "auto",
           "-cleanup", "-config", cfg.name, tla.name]
    try:
        p = subprocess.run(cmd, cwd=tla.parent, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout"
    out = p.stdout + p.stderr
    if "Model checking completed. No error has been found." in out:
        return out, "ok"
    if re.search(r"Error: (Invariant|Action property) \S+ is violated|Temporal properties were violated|"
                 r"Deadlock reached|Assumption .* is false|The property .* is violated", out):
        return out, "violation"
    return out, "error"


def translate_pluscal(jar: Path, tla: Path, timeout: int) -> str | None:
    if not PLUSCAL_RE.search(tla.read_text(encoding="utf-8")):
        return None
    p = subprocess.run(["java", "-cp", str(jar), "pcal.trans", "-nocfg", tla.name],
                       cwd=tla.parent, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        return (p.stdout + p.stderr)[-3000:]
    for junk in tla.parent.glob(tla.stem + ".old"):
        junk.unlink(missing_ok=True)
    return None


def trace_excerpt(out: str, limit: int = 60) -> str:
    lines = out.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("Error:")), None)
    if start is None:
        return "\n".join(lines[-limit:])
    seg = []
    for l in lines[start:]:
        if re.match(r"^\d+ states generated", l) or l.startswith("Finished in"):
            break
        if l.startswith("@!@!@"):
            continue
        seg.append(l)
    if len(seg) > limit:  # keep the error header and the END of the trace, where the law breaks
        head = [l for l in seg[:3] if l.startswith("Error:")]
        seg = head + ["   ... (earlier states omitted) ..."] + seg[-(limit - len(head) - 1):]
    return "\n".join(seg)


_OP_SEVERITY = {"violated": 3, "error": 2, "timeout": 2, "ok": 1}


def _record_op(ops: dict, name: str, entry: dict) -> None:
    """Record operator result without letting a later 'ok' overwrite an earlier failure."""
    prev = ops.get(name)
    if prev is None or _OP_SEVERITY.get(entry["status"], 0) >= _OP_SEVERITY.get(prev["status"], 0):
        ops[name] = entry


def tla_layer(root: Path, vdir: Path, laws: list[dict], timeout: int) -> dict:
    """Returns {'runs': [...], 'op': {op_name: {'status','spec','trace'}}, 'errors': [...]}."""
    res = {"runs": [], "op": {}, "errors": []}
    spec_dir = vdir / "spec"
    tlas = sorted(spec_dir.glob("*.tla")) if spec_dir.is_dir() else []
    pairs = [(t, t.with_suffix(".cfg")) for t in tlas if t.with_suffix(".cfg").is_file()]
    if not pairs:
        if any(l["tla"] for l in laws):
            res["errors"].append(f"no <Name>.tla + <Name>.cfg pair found in {spec_dir}")
        return res
    jar = find_tla_jar()
    if jar is None:
        res["errors"].append("tla2tools.jar unavailable (set TLA2TOOLS_JAR or allow github.com)")
        return res

    mapped_ops = {op for l in laws for op in l["tla"]}

    for tla, cfg in pairs:
        err = translate_pluscal(jar, tla, timeout)
        if err:
            res["errors"].append(f"PlusCal translation failed for {tla.name}:\n{err}")
            continue
        props = parse_cfg(cfg)
        out, outcome = run_tlc(jar, tla, cfg, timeout)
        run = {"spec": tla.name, "cfg": cfg.name, "outcome": outcome, **parse_tlc_stats(out)}
        res["runs"].append(run)
        checked = props["INVARIANT"] + props["PROPERTY"]
        if outcome == "ok":
            for op in checked:
                _record_op(res["op"], op, {"status": "ok", "spec": tla.name})
            continue
        if outcome in ("error", "timeout"):
            msg = f"TLC {outcome} on {tla.name}:\n" + "\n".join(out.splitlines()[-25:])
            res["errors"].append(msg)
            for op in checked:
                _record_op(res["op"], op, {"status": outcome, "spec": tla.name, "trace": msg})
            continue
        # violation: attribute it to the operator(s)
        trace = trace_excerpt(out)
        m = re.search(r"Error: (?:Invariant|Action property) (\S+) is violated", out)
        if m:
            bad = m.group(1)
            _record_op(res["op"], bad, {"status": "violated", "spec": tla.name, "trace": trace})
            if bad not in mapped_ops:
                res["errors"].append(f"Auxiliary invariant/property {bad} violated in {tla.name}:\n{trace}")
            # TLC stops at the first violation: re-check the remaining operators one by one
            for op in checked:
                if op != bad:
                    r_single = single_check(jar, tla, cfg, op, props, timeout)
                    _record_op(res["op"], op, r_single)
                    if r_single["status"] == "violated" and op not in mapped_ops:
                        res["errors"].append(
                            f"Auxiliary invariant/property {op} violated in {tla.name}:\n{r_single.get('trace', '')}"
                        )
        elif "Temporal properties were violated" in out or "Deadlock reached" in out:
            if "Deadlock reached" in out:
                res["errors"].append(
                    f"Deadlock reached in {tla.name} (add a law, or CHECK_DEADLOCK FALSE if termination is intended):\n{trace}"
                )
            for op in checked:
                r_single = single_check(jar, tla, cfg, op, props, timeout)
                _record_op(res["op"], op, r_single)
                if r_single["status"] == "violated" and op not in mapped_ops:
                    res["errors"].append(
                        f"Auxiliary invariant/property {op} violated in {tla.name}:\n{r_single.get('trace', '')}"
                    )
        else:
            res["errors"].append(f"Unattributed TLC violation in {tla.name}:\n{trace}")
    return res


CFG_KEYWORDS = {"CONSTANT", "CONSTANTS", "INIT", "NEXT", "SPECIFICATION", "SYMMETRY", "VIEW",
                "CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT", "ACTION_CONSTRAINTS",
                "CHECK_DEADLOCK", "POSTCONDITION", "ALIAS", "INVARIANT", "INVARIANTS",
                "PROPERTY", "PROPERTIES"}


def single_check(jar: Path, tla: Path, cfg: Path, op: str, props: dict, timeout: int) -> dict:
    """Re-run TLC with only `op` checked (deadlock checking off) to attribute a violation.

    A TLC .cfg is whitespace-insensitive, so we rebuild it token by token, dropping the
    INVARIANT/PROPERTY/CHECK_DEADLOCK sections.
    """
    text = re.sub(r"\\\*.*", "", cfg.read_text(encoding="utf-8"))
    text = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
    kept, section = [], None
    for tok in text.split():
        if tok.upper() in CFG_KEYWORDS:
            section = tok.upper()
            if section in ("INVARIANT", "INVARIANTS", "PROPERTY", "PROPERTIES", "CHECK_DEADLOCK"):
                continue
        elif section in ("INVARIANT", "INVARIANTS", "PROPERTY", "PROPERTIES", "CHECK_DEADLOCK"):
            continue
        kept.append(tok)
    kind = "INVARIANT" if op in props["INVARIANT"] else "PROPERTY"
    tmp = cfg.with_name(f"_{cfg.stem}__{op}.cfg")
    tmp.write_text(" ".join(kept) + f"\n{kind} {op}\nCHECK_DEADLOCK FALSE\n", encoding="utf-8")
    try:
        out, outcome = run_tlc(jar, tla, tmp, timeout)
    finally:
        tmp.unlink(missing_ok=True)
    if outcome == "ok":
        return {"status": "ok", "spec": tla.name}
    if outcome == "violation":
        return {"status": "violated", "spec": tla.name, "trace": trace_excerpt(out)}
    return {"status": outcome, "spec": tla.name, "trace": "\n".join(out.splitlines()[-25:])}


# --------------------------------------------------------------------------- Java

def detect_build(root: Path) -> tuple[list[str], list[str]] | None:
    """Return (command, report_globs) or None."""
    is_win = os.name == "nt"
    if (root / "pom.xml").is_file():
        wrapper = root / ("mvnw.cmd" if is_win else "mvnw")
        mvn = str(wrapper) if wrapper.is_file() else "mvn"
        return ([mvn, "-B", "-q", "-Dsurefire.failIfNoSpecifiedTests=false",
                 "-Dmaven.test.failure.ignore=true", "test"],
                ["**/target/surefire-reports/TEST-*.xml", "**/target/failsafe-reports/TEST-*.xml"])
    if any((root / f).is_file() for f in ("build.gradle", "build.gradle.kts")):
        wrapper = root / ("gradlew.bat" if is_win else "gradlew")
        gradle = str(wrapper) if wrapper.is_file() else "gradle"
        # cleanTest forces Gradle to re-execute tests instead of skipping as UP-TO-DATE
        return ([gradle, "cleanTest", "test", "--continue", "-q"], ["**/build/test-results/**/TEST-*.xml"])
    return None


def prod_frames(text: str, limit: int = 6) -> list[str]:
    frames = []
    for m in re.finditer(r"at ([\w$.]+)\(([\w$]+\.java):(\d+)\)", text or ""):
        cls, file, line = m.groups()
        if re.match(r"(java|javax|jdk|sun|org\.junit|org\.opentest4j|org\.assertj|net\.jqwik|"
                    r"org\.apache\.maven|org\.gradle|org\.hamcrest|worker\.org\.gradle)\.", cls):
            continue
        if re.search(r"(Test|Tests|LawTest|IT)(\$|\.|$)", cls.rsplit(".", 1)[0]) or "Test" in file:
            continue
        frames.append(f"{cls}({file}:{line})")
        if len(frames) >= limit:
            break
    return frames


def java_layer(root: Path, timeout: int) -> dict:
    res = {"build": None, "tests": [], "errors": []}
    build = detect_build(root)
    if build is None:
        res["errors"].append("no pom.xml or build.gradle found - law-tests cannot run")
        return res
    cmd, report_globs = build
    res["build"] = " ".join(cmd)
    started = time.time()
    try:
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        res["errors"].append(f"build tool not found: {cmd[0]}")
        return res
    except subprocess.TimeoutExpired:
        res["errors"].append(f"build timed out after {timeout}s: {' '.join(cmd)}")
        return res
    reports = []
    for g in report_globs:
        reports += [Path(f) for f in glob.glob(str(root / g), recursive=True)
                    if Path(f).stat().st_mtime >= started - 2]
    if not reports:
        tail = "\n".join((p.stdout + p.stderr).splitlines()[-40:])
        res["errors"].append(f"no fresh JUnit reports (compile failure?). Build exit {p.returncode}:\n{tail}")
        return res
    for rep in reports:
        try:
            tree = ET.parse(rep)
        except ET.ParseError:
            continue
        for tc in tree.iter("testcase"):
            name, cls = tc.get("name", ""), tc.get("classname", "")
            fail = tc.find("failure")
            if fail is None:
                fail = tc.find("error")
            skipped = tc.find("skipped") is not None
            detail = ""
            if fail is not None:
                detail = (fail.get("message") or "") + "\n" + (fail.text or "")
            res["tests"].append({
                "class": cls, "name": name,
                "status": "skipped" if skipped else ("failed" if fail is not None else "passed"),
                "message": (fail.get("message") or "")[:500] if fail is not None else "",
                "frames": prod_frames(detail) if fail is not None else [],
                # the law ID must be in the test METHOD name, e.g. law_L3_neverNegative
                "laws": sorted(set(LAW_ID_RE.findall(name))),
            })
    return res


# --------------------------------------------------------------------------- verdict

def verdict(laws, tla, java, mode):
    results = []
    for law in laws:
        r = {"id": law["id"], "name": law["name"], "statement": law["statement"], "kind": law["kind"],
             "code": law["code"], "tlc": "n/a", "tests": "n/a", "status": "PROVEN", "why": [],
             "trace": None, "failing_tests": []}
        if mode in ("all", "tla"):
            if not law["tla"]:
                if law.get("tla_none") and law["kind"] == "contract":
                    r["tlc"] = "none (java-only)"
                elif mode == "tla":
                    r["tlc"] = "missing"
                    r["why"].append(
                        "no TLA+ operator listed for this law (TLA+: none is only allowed for contract laws)"
                        if law.get("tla_none") else "no TLA+ operator listed for this law"
                    )
                else:
                    r["tlc"] = "none"
                    if law["kind"] != "contract":
                        # same rule as --tla-only, so the plan gate and the Stop gate agree
                        r["why"].append("invariant/property laws need a TLA+ operator "
                                        "(TLA+: none is only allowed for contract laws)")
                    elif not law.get("tla_none"):
                        r["why"].append("no TLA+ operator listed (set TLA+: none explicitly if contract is Java-only)")
            else:
                states = [tla["op"].get(op, {"status": "not-checked"}) for op in law["tla"]]
                if any(s["status"] == "violated" for s in states):
                    r["tlc"] = "violated"
                    bad = next(s for s in states if s["status"] == "violated")
                    r["trace"] = bad.get("trace")
                elif all(s["status"] == "ok" for s in states):
                    r["tlc"] = "ok"
                else:
                    r["tlc"] = ",".join(sorted({s["status"] for s in states}))
                    nc = [op for op in law["tla"] if tla["op"].get(op, {}).get("status") == "not-checked"
                          or op not in tla["op"]]
                    if nc:
                        r["why"].append(f"TLA+ operator(s) {nc} not listed under INVARIANT/PROPERTY in any .cfg")
                    else:
                        r["why"].append(f"TLC did not finish ({r['tlc']})")
        if mode in ("all", "java"):
            mine = [t for t in java["tests"] if law["id"] in t["laws"]]
            ran = [t for t in mine if t["status"] != "skipped"]
            # A test covering several laws (law_L1_L2_x) is blamed only on the laws its failure
            # message names ("L1 violated: ..."); if the message names none, on all of them.
            failed = [t for t in ran if t["status"] == "failed"
                      and (not LAW_ID_RE.search(t["message"]) or law["id"] in LAW_ID_RE.findall(t["message"]))]
            passed = [t for t in ran if t["status"] == "passed"]
            inconclusive = len(ran) - len(passed) - len(failed)  # failed on another law first
            if failed:
                r["tests"] = f"{len(failed)}/{len(ran)} failed"
                r["failing_tests"] = failed
            elif passed:
                r["tests"] = f"{len(passed)} passed" + (f", {inconclusive} inconclusive" if inconclusive else "")
            elif inconclusive:
                r["tests"] = f"{inconclusive} inconclusive"
                r["why"].append("its only law-tests stopped on another law's failure; fix that law first")
            else:
                r["tests"] = "missing" if not mine else "all skipped"
                r["why"].append(f"no executed law-test with '{law['id']}' in its method name"
                                + (" (skipped/disabled tests do not count)" if mine else ""))
        if r["tlc"] == "violated" or r["failing_tests"]:
            r["status"] = "DEFEATED"
        elif r["why"]:
            r["status"] = "UNPROVEN"
        results.append(r)
    return results


# --------------------------------------------------------------------------- approval
# Only a person may approve the laws. The marker holds a hash of every law block, so any change
# to a law after approval cancels the approval. `--approve` needs an interactive terminal.

APPROVAL_RE = re.compile(r"^Approved-by:\s*(?P<who>.+?)\s+on\s+(?P<date>\d{4}-\d{2}-\d{2})\s*"
                         r"\(sha256:\s*(?P<hash>[0-9a-f]{64})\)\s*$", re.M)
APPROVAL_LINE_RE = re.compile(r"^Approved-by:.*$\n?", re.M)


def laws_digest(text: str) -> str:
    """sha256 of the law blocks: everything from the first law heading, without approval lines,
    with trailing spaces and blank-line runs normalised."""
    body = APPROVAL_LINE_RE.sub("", text)
    first = re.search(r"^#{2,4}\s+L\d+\s*[:\-–—]", body, re.M)
    body = body[first.start():] if first else body
    lines = [l.rstrip() for l in body.splitlines()]
    norm = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def approval_status(laws_md: Path) -> dict:
    text = laws_md.read_text(encoding="utf-8")
    m = APPROVAL_RE.search(text)
    digest = laws_digest(text)
    if not m:
        return {"state": "missing", "digest": digest}
    info = {"who": m.group("who"), "date": m.group("date"), "digest": digest}
    info["state"] = "approved" if m.group("hash") == digest else "stale"
    return info


def approval_required() -> bool:
    return os.environ.get("LAW_REQUIRE_APPROVAL", "1").strip().lower() not in ("0", "false", "no", "off")


def approve(laws_md: Path, laws: list[dict], who: str) -> int:
    """Interactive approval by a person. Refuses to run without a terminal."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("Approval needs a person at an interactive terminal; it cannot run from an agent, a script "
              "or CI. Ask the user to run this command themselves.", file=sys.stderr)
        return 3
    who = who.strip()
    if not who or "\n" in who:
        print("Give your name: --approve \"Your Name\"", file=sys.stderr)
        return 3
    print(f"You are about to approve {len(laws)} law(s) in {laws_md}:\n")
    for law in laws:
        print(f"  {law['id']} ({law['kind']}): {law['name']}\n      {law['statement']}\n")
    print("After approval, any change to these laws cancels the approval.")
    try:
        answer = input('Type "approve" to approve these laws as ' + who + ": ")
    except EOFError:
        answer = ""
    if answer.strip() != "approve":
        print("Not approved.")
        return 3
    text = laws_md.read_text(encoding="utf-8")
    marker = f"Approved-by: {who} on {time.strftime('%Y-%m-%d')} (sha256: {laws_digest(text)})"
    text = APPROVAL_LINE_RE.sub("", text)
    title = re.search(r"^# .*$\n?", text, re.M)
    if title:
        text = text[:title.end()] + "\n" + marker + "\n" + text[title.end():]
    else:
        text = marker + "\n\n" + text
    text = re.sub(r"\n{3,}", "\n\n", text)
    laws_md.write_text(text, encoding="utf-8")
    print(f"Approved. Wrote to {laws_md}:\n  {marker}")
    return 0


def apply_approval(results: list[dict], status: dict) -> None:
    """Unapproved or changed laws cannot be PROVEN: a wrong law makes the whole proof worthless."""
    if status["state"] == "approved" or not approval_required():
        return
    why = ("the laws are not approved by the user yet (the user runs: verify.py --approve \"Name\")"
           if status["state"] == "missing" else
           f"the laws changed after {status['who']} approved them on {status['date']}; the user must approve again")
    for r in results:
        r["why"].append(why)
        if r["status"] == "PROVEN":
            r["status"] = "UNPROVEN"


def render(results, errors, mode, tlc_runs=None, approval=None) -> str:
    lines = [f"LAW VERIFICATION ({mode})", "=" * 60]
    if approval:
        st = approval["state"]
        lines.append("APPROVAL: " + (f"approved by {approval['who']} on {approval['date']}" if st == "approved" else
                     "MISSING - the user has not approved these laws" if st == "missing" else
                     f"STALE - laws changed after {approval['who']} approved them on {approval['date']}")
                     + ("" if approval_required() else " (not required: LAW_REQUIRE_APPROVAL=0)"))
        lines.append("-" * 60)
    for r in results:
        lines.append(f"[{r['status']:8}] {r['id']}: {r['name']}   TLC={r['tlc']}  tests={r['tests']}")
        if r["status"] == "DEFEATED":
            lines.append(f"    Law: {r['statement']}")
            if r["tlc"] == "violated":
                lines.append("    -> The DESIGN/PLAN violates this law. TLC counterexample:")
                lines += ["       " + l for l in (r["trace"] or "").splitlines()[:40]]
            for t in r["failing_tests"]:
                lines.append(f"    -> The CODE violates this law. Failing law-test {t['class']}.{t['name']}")
                if t["message"]:
                    lines.append(f"       message: {t['message'][:300]}")
                for fr in t["frames"]:
                    lines.append(f"       suspect: {fr}")
            if r["code"]:
                lines.append(f"    Responsible code (from LAWS.md): {', '.join(r['code'])}")
        for w in r["why"]:
            lines.append(f"    unproven: {w}")
    if tlc_runs:
        stat_lines = []
        for run in tlc_runs:
            if "distinct_states" in run:
                diam = f", diameter {run['diameter']}" if "diameter" in run else ""
                stat_lines.append(f"  {run['spec']}: {run['distinct_states']:,} distinct states{diam} ({run['outcome']})")
        if stat_lines:
            lines.append("-" * 60)
            lines.append("TLC COVERAGE:")
            lines.extend(stat_lines)
    if errors:
        lines.append("-" * 60)
        lines.append("TOOL ERRORS:")
        for e in errors:
            lines += ["  " + l for l in e.splitlines()[:30]]
    d = sum(r["status"] == "DEFEATED" for r in results)
    u = sum(r["status"] == "UNPROVEN" for r in results)
    lines.append("-" * 60)
    lines.append(f"SUMMARY: {len(results)} laws, {len(results)-d-u} proven, {d} defeated, {u} unproven")
    if d:
        lines.append("A defeated law means the plan or code is incorrect. Fix the plan/code, "
                     "never the law or the law-test.")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("CLAUDE_PROJECT_DIR", "."))
    ap.add_argument("--verification-dir", default=os.environ.get("LAW_VERIFY_DIR", "verification"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--tla-only", action="store_true")
    g.add_argument("--java-only", action="store_true")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("--skip-if-no-laws", action="store_true",
                    help="exit 0 when verification/LAWS.md does not exist (for CI and git hooks)")
    ap.add_argument("--timeout", type=int, default=int(os.environ.get("LAW_VERIFY_TIMEOUT", "400")))
    ap.add_argument("--approve", metavar="NAME",
                    help="approve the current laws as NAME (a person at an interactive terminal only)")
    ap.add_argument("--approval-status", action="store_true", help="print the approval state and exit")
    a = ap.parse_args(argv)

    root = Path(a.root).resolve()
    vdir = root / a.verification_dir
    laws_md = vdir / "LAWS.md"
    if not laws_md.is_file():
        if a.skip_if_no_laws:
            print(f"No {laws_md}: nothing to verify (skipped).")
            return 0
        print(f"No {laws_md}. Write the laws first (see assets/LAWS.template.md).")
        return 2
    try:
        laws = parse_laws(laws_md)
    except ValueError as e:
        print(str(e))
        return 2
    if not laws:
        print(f"{laws_md} has no laws (expected headings like '### L1: Name').")
        return 2
    if a.approve is not None:
        return approve(laws_md, laws, a.approve)
    approval = approval_status(laws_md)
    if a.approval_status:
        print(json.dumps(approval))
        return 0 if approval["state"] == "approved" else 2

    mode = "tla" if a.tla_only else "java" if a.java_only else "all"
    tla = {"runs": [], "op": {}, "errors": []}
    java = {"build": None, "tests": [], "errors": []}
    if mode in ("all", "tla"):
        tla = tla_layer(root, vdir, laws, a.timeout)
    if mode in ("all", "java"):
        java = java_layer(root, a.timeout)
    results = verdict(laws, tla, java, mode)
    apply_approval(results, approval)
    errors = tla["errors"] + java["errors"]

    known = {l["id"] for l in laws}
    orphans = sorted({i for t in java["tests"] for i in t["laws"]} - known)
    if orphans:
        errors.append(f"law-tests reference unknown law IDs {orphans} (add them to LAWS.md)")

    report = {"time": time.time(), "mode": mode, "approval": approval, "laws": results, "errors": errors,
              "tlc_runs": tla["runs"], "build": java["build"],
              "summary": {s: sum(r["status"] == s for r in results) for s in ("PROVEN", "DEFEATED", "UNPROVEN")}}
    try:
        (vdir / ("report.json" if mode == "all" else f"report-{mode}.json")).write_text(
            json.dumps(report, indent=2), encoding="utf-8")
    except OSError:
        pass
    print(json.dumps(report, indent=2) if a.json else render(results, errors, mode, tla["runs"], approval))
    if report["summary"]["DEFEATED"]:
        return 1
    if report["summary"]["UNPROVEN"] or errors:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
