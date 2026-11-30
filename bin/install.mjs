#!/usr/bin/env node
// Installer for the tla-java Claude Code skill. No dependencies (Node 18+).
//
//   npx github:hexennacht/TLA-Java                     install for your user (~/.claude/skills)
//   npx github:hexennacht/TLA-Java --project [DIR]     install into DIR/.claude/skills (default: cwd)
//   ... --hooks                                        also install the gates into settings.json
//   ... --force                                        replace an existing installation
//   ... --uninstall                                    remove the hooks and the skill

import { cpSync, existsSync, rmSync, mkdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL = "tla-java";
const SOURCE = join(dirname(fileURLToPath(import.meta.url)), "..", "skills", SKILL);

function usage(code = 0) {
  console.log(`Usage: npx github:hexennacht/TLA-Java [options]

Options:
  --user             Install into ~/.claude/skills/${SKILL} (default)
  --project [DIR]    Install into DIR/.claude/skills/${SKILL} (DIR defaults to the current directory)
  --hooks            Also install the plan/edit/stop gates into the matching settings.json
  --force            Replace an existing installation
  --uninstall        Remove the gates from settings.json and remove the skill
  -h, --help         Show this help`);
  process.exit(code);
}

function parseArgs(argv) {
  const opts = { scope: "user", dir: null, hooks: false, force: false, uninstall: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--user") opts.scope = "user";
    else if (a === "--project") {
      opts.scope = "project";
      if (argv[i + 1] && !argv[i + 1].startsWith("-")) opts.dir = argv[++i];
    } else if (a === "--hooks") opts.hooks = true;
    else if (a === "--force") opts.force = true;
    else if (a === "--uninstall") opts.uninstall = true;
    else if (a === "-h" || a === "--help") usage(0);
    else {
      console.error(`Unknown option: ${a}`);
      usage(1);
    }
  }
  return opts;
}

function findPython() {
  for (const cmd of ["python3", "python"]) {
    const r = spawnSync(cmd, ["--version"], { encoding: "utf8" });
    if (r.status === 0 && /Python 3\./.test(r.stdout + r.stderr)) return cmd;
  }
  return null;
}

function hasJava() {
  return spawnSync("java", ["-version"], { encoding: "utf8" }).status === 0;
}

function runHookInstaller(python, target, opts, extra = []) {
  const scopeArgs = opts.scope === "user" ? ["--user"] : ["--project", opts.root];
  const r = spawnSync(python, ["-I", join(target, "scripts", "install_hooks.py"), ...scopeArgs, ...extra], {
    stdio: "inherit",
  });
  return r.status === 0;
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  opts.root = opts.scope === "user" ? homedir() : resolve(opts.dir ?? process.cwd());
  const target = join(opts.root, ".claude", "skills", SKILL);
  const python = findPython();

  if (opts.uninstall) {
    if (existsSync(target) && python) runHookInstaller(python, target, opts, ["--uninstall"]);
    else if (!python) console.warn("Python 3 not found: remove the tla-java hooks from settings.json by hand.");
    rmSync(target, { recursive: true, force: true });
    console.log(`Removed ${target}`);
    return;
  }

  if (!existsSync(join(SOURCE, "SKILL.md"))) {
    console.error(`Skill source not found at ${SOURCE}. The package is incomplete.`);
    process.exit(1);
  }
  if (existsSync(target) && !opts.force) {
    console.error(`${target} already exists. Use --force to replace it.`);
    process.exit(1);
  }
  rmSync(target, { recursive: true, force: true });
  mkdirSync(dirname(target), { recursive: true });
  cpSync(SOURCE, target, { recursive: true, filter: (src) => !src.includes("__pycache__") });
  console.log(`Installed the ${SKILL} skill in ${target}`);

  if (!python) console.warn("WARNING: Python 3 not found. The hooks and verify.py need Python 3.");
  if (!hasJava()) console.warn("WARNING: Java not found. TLC and the law-tests need Java 11 or later.");

  if (opts.hooks) {
    if (!python) {
      console.error("Cannot install the hooks without Python 3.");
      process.exit(1);
    }
    if (!runHookInstaller(python, target, opts)) process.exit(1);
  } else {
    console.log("The gates are active after the skill is invoked in a session.");
    console.log("To run the gates in every session, add --hooks.");
  }
}

main();
