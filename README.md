# tla-java

tla-java is a skill for Claude Code. It verifies Java plans and Java code against a set of laws.

A law is a rule that must be true in all possible executions of your system.
If a law is not true, the plan or the code has a bug.

The skill uses two layers of proof:

1. **TLC** examines a TLA+ model of the plan. TLC finds design bugs before you write code.
2. **JUnit law-tests** examine the real Java code. The tests find code that does not agree with the design.

Hooks stop Claude when a law is not proven. Claude cannot show a plan or finish a task until all laws are proven.

The method follows Leslie Lamport, *Principles and Specifications of Concurrent Systems* (the TLA+ hyperbook).

## Contents

- [What the skill does](#what-the-skill-does)
- [Requirements](#requirements)
- [Install](#install)
- [Remove](#remove)
- [Use the skill](#use-the-skill)
- [Law statuses](#law-statuses)
- [Files in your project](#files-in-your-project)
- [Settings](#settings)
- [Limits](#limits)
- [Repository layout](#repository-layout)
- [License](#license)

## What the skill does

### The laws

You keep the laws in the file `verification/LAWS.md` in your project.
The laws are the source of truth.

Each law has these parts:

| Part | Description |
|------|-------------|
| ID | A label, for example `L1`. |
| Statement | One precise sentence. For example: "The balance of each account is never less than 0." |
| Kind | `invariant` (always true), `property` (something good occurs at a later time), or `contract` (the precondition and the postcondition of a method). |
| TLA+ | The name of the TLA+ operator that states the law. |
| Java | The name pattern of the law-tests, for example `law_L1_*`. |
| Code | The Java files that must obey the law. |

Only you can change a law. Claude must not change a law to make a test pass.

### The two layers of proof

| Layer | Tool | What it examines | Result when a law is not true |
|-------|------|------------------|-------------------------------|
| 1. Design | TLC (TLA+ model checker) | A TLA+ or PlusCal model of the plan. TLC examines all reachable states. | A counterexample. The counterexample shows each step that breaks the law. The plan is wrong. |
| 2. Code | JUnit law-tests | The real Java classes, with many threads and many inputs. | A failed test, the stack trace, and the responsible files. The code is wrong. |

The script `verify.py` runs the two layers. It connects each result to a law ID.

### The hooks

| Event | Action of the hook |
|-------|--------------------|
| Claude shows a plan (`ExitPlanMode`) | The hook stops the plan if the plan has no `## Laws` section. It also stops the plan if the plan does not refer to all laws, or if TLC finds that a law is not true. |
| Claude edits a file | The hook tells Claude which laws apply to the Java file. It gives a warning if Claude edits a law, a model, or disables a law-test. |
| Claude tries to stop | The hook runs the full verification. It blocks the stop while a law is `DEFEATED` or `UNPROVEN`. |

The hooks do nothing in projects that have no Java files and no `LAWS.md` file.

## Requirements

| Item | Version | Use |
|------|---------|-----|
| Claude Code | Current version | Runs the skill and the hooks. |
| Node.js | 18 or later | Runs the installer (`npx`). |
| Python | 3.8 or later | Runs `verify.py` and the hooks. |
| Java | 11 or later | Runs TLC and the law-tests. |
| Maven or Gradle | Any current version | Builds the project and runs the JUnit 5 law-tests. |

The first run downloads `tla2tools.jar` from GitHub to `~/.cache/tla/`.
If your network blocks GitHub, download the file yourself and set `TLA2TOOLS_JAR`.

## Install

### Install with npx

You do not need to install a package first. `npx` gets the installer from GitHub.

To install the skill for your user (all your projects), do this step:

```bash
npx github:hexennacht/TLA-Java
```

The installer copies the skill to `~/.claude/skills/tla-java`.

To install the skill in one project, do these steps:

1. Go to the root directory of the project.
2. Run this command:

   ```bash
   npx github:hexennacht/TLA-Java --project
   ```

The installer copies the skill to `.claude/skills/tla-java` in the project.
You can commit this directory. Then your team gets the same skill.

### Turn on the gates for all sessions

By default, the hooks start only after Claude uses the skill in a session.
To start the hooks in all sessions, add the `--hooks` option:

```bash
npx github:hexennacht/TLA-Java --hooks              # user settings
npx github:hexennacht/TLA-Java --project --hooks    # project settings
```

The installer adds the hooks to `settings.json`. It keeps your other settings and makes a backup copy first.

### Installer options

| Option | Description |
|--------|-------------|
| `--user` | Install into `~/.claude/skills/tla-java`. This is the default. |
| `--project [DIR]` | Install into `DIR/.claude/skills/tla-java`. If you do not give `DIR`, the installer uses the current directory. |
| `--hooks` | Also add the hooks to the applicable `settings.json`. |
| `--force` | Replace an installation that exists. |
| `--uninstall` | Remove the hooks and the skill. |
| `-h`, `--help` | Show the help. |

### Install manually

If you cannot use `npx`, do these steps:

1. Clone this repository.
2. Copy the directory `skills/tla-java` to `~/.claude/skills/tla-java` or to `<project>/.claude/skills/tla-java`.
3. Optional: to start the hooks in all sessions, run this command:

   ```bash
   python3 -I ~/.claude/skills/tla-java/scripts/install_hooks.py --user
   ```

## Remove

To remove the skill and its hooks, use the same scope that you used for the installation:

```bash
npx github:hexennacht/TLA-Java --uninstall
npx github:hexennacht/TLA-Java --project --uninstall
```

## Use the skill

Claude uses the skill when a task changes Java logic that has state or is critical.
Examples are concurrency, state machines, money, inventory, schedulers, caches, retries, and protocols.
You can also ask for the skill. For example: "Use tla-java to verify the transfer service."

### Procedure

1. **Write the laws.**
   Claude copies `assets/LAWS.template.md` to `verification/LAWS.md`.
   Claude writes the laws from your requirements.
   Read the laws and make sure that they are correct.

   > **CAUTION:** A wrong law makes the full proof wrong. Examine each statement carefully.

2. **Prove the plan.**
   Claude writes a TLA+ or PlusCal model of the plan in `verification/spec/`.
   Each law becomes an `INVARIANT` or a `PROPERTY` in the `.cfg` file.
   Claude runs this command until TLC proves all laws:

   ```bash
   python3 -I ~/.claude/skills/tla-java/scripts/verify.py --root . --tla-only
   ```

3. **Show the plan.**
   The plan must have a `## Laws` section. This section connects each law to the plan steps that keep the law true.
   The plan hook does the check again before you see the plan.

4. **Prove the code.**
   Claude writes the Java code and the law-tests.
   The name of each law-test method must contain the law ID, for example `law_L1_balanceNeverNegative`.
   Claude runs the full verification:

   ```bash
   python3 -I ~/.claude/skills/tla-java/scripts/verify.py --root .
   ```

5. **Read the report.**
   Claude gives a table of the laws and their status.
   Claude also gives the limits of the model, for example "2 threads, balances 0 to 3, 863 distinct states".

### Rules for a law that is not true

- A defeated law means that there is a bug. Claude must repair the plan or the code.
- Claude must not delete, disable, or weaken a law or a law-test.
- Claude must not make the TLA+ model more atomic than the Java code. This can hide a race condition.
- If Claude thinks that a law is wrong, Claude must stop and ask you.

## Law statuses

| Status | Meaning |
|--------|---------|
| `PROVEN` | TLC proved the law (if the law has a TLA+ operator), and all its law-tests passed. |
| `DEFEATED` | TLC found a counterexample, or a law-test failed. The plan or the code is wrong. |
| `UNPROVEN` | There is no TLA+ check or no law-test for the law, or a tool did not run. |

`verify.py` gives these exit codes:

| Exit code | Meaning |
|-----------|---------|
| 0 | All laws are `PROVEN`. |
| 1 | One or more laws are `DEFEATED`. |
| 2 | No law is `DEFEATED`, but one or more laws are `UNPROVEN`, or a tool failed. |

## Files in your project

```
verification/
  LAWS.md            The laws (the source of truth)
  spec/<Name>.tla    The TLA+ or PlusCal model of the design
  spec/<Name>.cfg    The TLC configuration (CONSTANTS, SPECIFICATION, INVARIANT, PROPERTY)
  report.json        The result of verify.py. Do not edit this file. You can add it to .gitignore.
src/test/java/.../*LawTest.java
                     The law-tests. Each method name contains a law ID.
```

## Settings

You can set these environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `TLA2TOOLS_JAR` | (none) | The path to a `tla2tools.jar` file. Use this when the download is not possible. |
| `TLA2TOOLS_SHA256` | (none) | The SHA-256 checksum of `tla2tools.jar`. If you set it, `verify.py` refuses a file with a different checksum. |
| `LAW_VERIFY_DIR` | `verification` | The directory that contains `LAWS.md` and `spec/`. |
| `LAW_VERIFY_TIMEOUT` | `400` | The time limit in seconds for each TLC run and for the build. |
| `LAW_GATE_TIMEOUT` | `850` | The time limit in seconds for the full verification in a hook. |
| `LAW_GATE_MAX_BLOCKS` | `3` | The number of times the stop hook blocks in one session. After this number, Claude can stop, but the hook shows an `UNVERIFIED` warning. |

## Limits

- TLC proves a law only inside the bounds of the model, for example 2 threads and 3 accounts. Larger systems can have bugs that a small model does not show.
- Law-tests give strong evidence, but they are not a mathematical proof.
- The proof is only as good as the laws. Read the laws carefully.
- Claude Code documents hooks in skill files for `PreToolUse`. The documentation does not state if a `Stop` hook in a skill file is supported. To make sure that all hooks run, install them with `--hooks`.
- The claude.ai skill upload does not accept the `hooks` field. Use this skill in Claude Code.

## Repository layout

```
bin/install.mjs          The npx installer (no dependencies)
skills/tla-java/
  SKILL.md               The skill instructions and the hook definitions
  scripts/verify.py      Runs TLC and the law-tests, and connects the results to the laws
  scripts/law_gate.py    The plan, edit, and stop hooks
  scripts/install_hooks.py
                         Adds the hooks to settings.json or removes them
  references/            The law format, Java-to-TLA+ mapping, and law-test guide
  assets/                Templates: LAWS.md, a TLA+ model, a TLC configuration, a JUnit law-test
```

## License

This project uses the MIT License. Refer to [LICENSE](LICENSE).
