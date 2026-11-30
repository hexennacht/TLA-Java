#!/usr/bin/env node
// tla-java installer and CLI. No dependencies (Node 18+).
//
//   npx github:hexennacht/TLA-Java [install] [--agent LIST] [--user | --project [DIR]] [--hooks] [--force]
//   npx github:hexennacht/TLA-Java install --uninstall [--agent LIST] [--user | --project [DIR]]
//   npx github:hexennacht/TLA-Java verify [verify.py options]
//   npx github:hexennacht/TLA-Java git-hook [--repo DIR] [--uninstall]
//   npx github:hexennacht/TLA-Java ci [--project DIR] [--force]

import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync, copyFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL = "tla-java";
const SOURCE = join(dirname(fileURLToPath(import.meta.url)), "..", "skills", SKILL);
const AGENTS = ["claude", "codex", "cursor", "copilot", "gemini", "pi", "opencode"];

const HELP = `tla-java - verify Java plans and code against LAWS (TLA+/TLC + JUnit law-tests)

Usage: npx github:hexennacht/TLA-Java [command] [options]

Commands:
  install            Install the skill (default command)
  verify [args]      Run verify.py from this package (e.g. verify --root . --skip-if-no-laws)
  approve "Name"     Approve the laws in verification/LAWS.md (you, at a terminal; --root DIR)
  git-hook           Install the agent-neutral git pre-push gate (--repo DIR, --uninstall)
  ci                 Write .github/workflows/tla-java.yml (--project DIR, --force)

Install options:
  --agent LIST       Comma-separated agents, or "all" (default: claude)
                     ${AGENTS.join(", ")}
  --user             Install for your user (default)
  --project [DIR]    Install into a project (DIR defaults to the current directory)
  --hooks            Also install each agent's gates (hooks, extension or plugin)
  --opencode-v1      Write the OpenCode 1.x plugin instead of the 2.x plugin
  --force            Replace an existing installation
  --uninstall        Remove the gates and the skill for the given agents
  -h, --help         Show this help

Skill locations:
  claude             .claude/skills/tla-java       (keeps the Claude hooks in SKILL.md)
  all other agents   .agents/skills/tla-java       (shared by Codex, Cursor, Copilot, Gemini CLI, Pi, OpenCode)`;

function fail(msg) {
  console.error(msg);
  process.exit(1);
}

function findPython() {
  for (const cmd of ["python3", "python"]) {
    const r = spawnSync(cmd, ["--version"], { encoding: "utf8" });
    if (r.status === 0 && /Python 3\./.test(r.stdout + r.stderr)) return cmd;
  }
  return null;
}

function requirePython() {
  const py = findPython();
  if (!py) fail("Python 3 is required (python3 or python on PATH).");
  return py;
}

function hasJava() {
  return spawnSync("java", ["-version"], { encoding: "utf8" }).status === 0;
}

function parseInstall(argv) {
  const o = { agents: ["claude"], scope: "user", dir: null, hooks: false, force: false, uninstall: false, ocV1: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--agent" || a === "--agents") {
      const v = argv[++i] ?? "";
      o.agents = v === "all" ? [...AGENTS] : v.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
      const bad = o.agents.filter((x) => !AGENTS.includes(x));
      if (bad.length || !o.agents.length) fail(`Unknown agent(s): ${bad.join(", ") || "(none)"}. Use: ${AGENTS.join(", ")}, all`);
    } else if (a === "--user") o.scope = "user";
    else if (a === "--project") {
      o.scope = "project";
      if (argv[i + 1] && !argv[i + 1].startsWith("-")) o.dir = argv[++i];
    } else if (a === "--hooks") o.hooks = true;
    else if (a === "--force") o.force = true;
    else if (a === "--uninstall") o.uninstall = true;
    else if (a === "--opencode-v1") o.ocV1 = true;
    else if (a === "-h" || a === "--help") {
      console.log(HELP);
      process.exit(0);
    } else fail(`Unknown option: ${a}\n\n${HELP}`);
  }
  o.root = o.scope === "user" ? homedir() : resolve(o.dir ?? process.cwd());
  return o;
}

// Remove the Claude-only `hooks:` block from SKILL.md frontmatter for other agents.
function stripHooksFrontmatter(skillMd) {
  const text = readFileSync(skillMd, "utf8");
  const m = text.match(/^---\n([\s\S]*?)\n---\n/);
  if (!m) return;
  const lines = m[1].split("\n");
  const kept = [];
  let skipping = false;
  for (const line of lines) {
    if (/^hooks:\s*$/.test(line)) {
      skipping = true;
      continue;
    }
    if (skipping && /^\S/.test(line)) skipping = false;
    if (!skipping) kept.push(line);
  }
  writeFileSync(skillMd, `---\n${kept.join("\n")}\n---\n` + text.slice(m[0].length));
}

function skillTargets(o) {
  const targets = [];
  if (o.agents.includes("claude")) targets.push({ dir: join(o.root, ".claude", "skills", SKILL), claude: true });
  if (o.agents.some((a) => a !== "claude")) targets.push({ dir: join(o.root, ".agents", "skills", SKILL), claude: false });
  return targets;
}

function hookInstaller(python, skillDir, o, agent, extra = []) {
  const scope = o.scope === "user" ? ["--user"] : ["--project", o.root];
  const args = ["-I", join(skillDir, "scripts", "install_hooks.py"), "--agent", agent, ...scope, ...extra];
  if (agent === "opencode" && o.ocV1) args.push("--opencode-v1");
  return spawnSync(python, args, { stdio: "inherit" }).status === 0;
}

function cmdInstall(argv) {
  const o = parseInstall(argv);
  const targets = skillTargets(o);
  if (o.uninstall) {
    const py = findPython();
    const src = targets.find((t) => existsSync(t.dir))?.dir ?? SOURCE;
    for (const agent of o.agents) {
      if (py) hookInstaller(py, src, o, agent, ["--uninstall"]);
      else console.warn(`Python 3 not found: remove the ${agent} gates by hand.`);
    }
    for (const t of targets) {
      rmSync(t.dir, { recursive: true, force: true });
      console.log(`Removed ${t.dir}${t.claude ? "" : " (shared by all non-Claude agents)"}`);
    }
    return;
  }
  if (!existsSync(join(SOURCE, "SKILL.md"))) fail(`Skill source not found at ${SOURCE}. The package is incomplete.`);
  for (const t of targets) {
    if (existsSync(t.dir) && !o.force) fail(`${t.dir} already exists. Use --force to replace it.`);
  }
  for (const t of targets) {
    rmSync(t.dir, { recursive: true, force: true });
    mkdirSync(dirname(t.dir), { recursive: true });
    cpSync(SOURCE, t.dir, { recursive: true, filter: (s) => !s.includes("__pycache__") });
    if (!t.claude) stripHooksFrontmatter(join(t.dir, "SKILL.md"));
    console.log(`Installed the ${SKILL} skill in ${t.dir}`);
  }
  if (!findPython()) console.warn("WARNING: Python 3 not found. The gates and verify.py need Python 3.");
  if (!hasJava()) console.warn("WARNING: Java not found. TLC and the law-tests need Java 11 or later.");

  if (o.hooks) {
    const py = requirePython();
    for (const agent of o.agents) {
      const t = targets.find((x) => x.claude === (agent === "claude"));
      if (!hookInstaller(py, t.dir, o, agent)) process.exit(1);
    }
  } else {
    if (o.agents.includes("claude")) console.log("Claude Code: the gates in SKILL.md start after the skill is invoked.");
    console.log("To install each agent's gates for every session, add --hooks.");
  }
  console.log("Agent-neutral gates: `git-hook` (pre-push) and `ci` (GitHub Actions).");
}

function installedSkillDir(start) {
  const cands = [
    join(start, ".agents", "skills", SKILL),
    join(start, ".claude", "skills", SKILL),
    join(homedir(), ".agents", "skills", SKILL),
    join(homedir(), ".claude", "skills", SKILL),
  ];
  return cands.find((d) => existsSync(join(d, "scripts", "verify.py"))) ?? null;
}

function cmdVerify(argv) {
  const py = requirePython();
  const r = spawnSync(py, ["-I", join(SOURCE, "scripts", "verify.py"), ...argv], { stdio: "inherit" });
  process.exit(r.status ?? 1);
}

function cmdApprove(argv) {
  // Interactive on purpose: verify.py refuses to approve without a terminal, so an agent cannot.
  const py = requirePython();
  const name = argv.find((a) => !a.startsWith("-") && argv[argv.indexOf(a) - 1] !== "--root");
  if (!name) fail('Usage: npx github:hexennacht/TLA-Java approve "Your Name" [--root DIR]');
  const i = argv.indexOf("--root");
  const root = i >= 0 && argv[i + 1] ? resolve(argv[i + 1]) : process.cwd();
  const r = spawnSync(py, ["-I", join(SOURCE, "scripts", "verify.py"), "--root", root, "--approve", name], {
    stdio: "inherit",
  });
  process.exit(r.status ?? 1);
}

function cmdGitHook(argv) {
  const py = requirePython();
  let repo = process.cwd();
  const i = argv.indexOf("--repo");
  if (i >= 0 && argv[i + 1]) repo = resolve(argv[i + 1]);
  // Prefer an installed copy: the npx cache is temporary, the hook must point at a stable path.
  const dir = installedSkillDir(repo);
  if (!dir && !argv.includes("--uninstall")) {
    fail("Install the skill first (e.g. npx github:hexennacht/TLA-Java --agent all --project), then run git-hook.");
  }
  const r = spawnSync(py, ["-I", join(dir ?? SOURCE, "scripts", "install_git_hook.py"), ...argv], { stdio: "inherit" });
  process.exit(r.status ?? 1);
}

function cmdCi(argv) {
  let dir = process.cwd();
  const i = argv.indexOf("--project");
  if (i >= 0 && argv[i + 1] && !argv[i + 1].startsWith("-")) dir = resolve(argv[i + 1]);
  const dest = join(dir, ".github", "workflows", "tla-java.yml");
  if (existsSync(dest) && !argv.includes("--force")) fail(`${dest} already exists. Use --force to replace it.`);
  mkdirSync(dirname(dest), { recursive: true });
  copyFileSync(join(SOURCE, "assets", "ci", "tla-java.yml"), dest);
  console.log(`Wrote ${dest}`);
  console.log("Make the 'laws' check required in branch protection to block merges with a defeated law.");
}

const argv = process.argv.slice(2);
const cmd = argv[0] && !argv[0].startsWith("-") ? argv[0] : "install";
const rest = cmd === "install" && argv[0] !== "install" ? argv : argv.slice(1);
switch (cmd) {
  case "install":
    cmdInstall(rest);
    break;
  case "verify":
    cmdVerify(rest);
    break;
  case "approve":
    cmdApprove(rest);
    break;
  case "git-hook":
    cmdGitHook(rest);
    break;
  case "ci":
    cmdCi(rest);
    break;
  case "help":
    console.log(HELP);
    break;
  default:
    fail(`Unknown command: ${cmd}\n\n${HELP}`);
}
