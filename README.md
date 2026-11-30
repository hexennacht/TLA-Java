# tla-java

tla-java is a skill for coding agents. It verifies Java plans and Java code against a set of laws.

A law is a rule that must be true in all possible executions of your system.
If a law is not true, the plan or the code has a bug.

The skill uses two layers of proof:

1. **TLC** examines a TLA+ model of the plan. TLC finds design bugs before you write code.
2. **JUnit law-tests** examine the real Java code. The tests find code that does not agree with the design.

Gates stop the agent when a law is not proven. The agent cannot finish a task until all laws are proven.

The skill works with these agents:
Claude Code, OpenAI Codex CLI, Cursor, GitHub Copilot, Gemini CLI, Pi, and OpenCode.
A git hook and a CI workflow also do the check for all agents and for humans.

The method follows Leslie Lamport, *Principles and Specifications of Concurrent Systems* (the TLA+ hyperbook).

## Contents

- [What the skill does](#what-the-skill-does)
- [Supported agents](#supported-agents)
- [Requirements](#requirements)
- [Install](#install)
- [Approve the laws](#approve-the-laws)
- [Agent-neutral gates](#agent-neutral-gates)
- [Remove](#remove)
- [Use the skill](#use-the-skill)
- [Law statuses](#law-statuses)
- [Files in your project](#files-in-your-project)
- [Settings](#settings)
- [Example](#example)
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

Only you can change a law. The agent must not change a law to make a test pass.

Only you can approve the laws. Until you approve them, all laws are `UNPROVEN` (refer to [Approve the laws](#approve-the-laws)).

### The two layers of proof

| Layer | Tool | What it examines | Result when a law is not true |
|-------|------|------------------|-------------------------------|
| 1. Design | TLC (TLA+ model checker) | A TLA+ or PlusCal model of the plan. TLC examines all reachable states. | A counterexample. The counterexample shows each step that breaks the law. The plan is wrong. |
| 2. Code | JUnit law-tests | The real Java classes, with many threads and many inputs. | A failed test, the stack trace, and the responsible files. The code is wrong. |

The script `verify.py` runs the two layers. It connects each result to a law ID.

### The gates

| Gate | When it runs | Action |
|------|--------------|--------|
| Plan gate | The agent shows a plan. | It stops the plan if the plan has no `## Laws` section, does not refer to all laws, or if TLC finds that a law is not true. |
| Edit note | The agent edits a file. | It tells the agent which laws apply to the Java file. It gives a warning if the agent edits a law or a model, or disables a law-test. |
| Stop gate | The agent tries to stop. | It runs the full verification. It blocks the stop while a law is `DEFEATED` or `UNPROVEN`. |
| Git pre-push gate | A person or an agent runs `git push`. | It runs the full verification. It blocks the push while a law is `DEFEATED` or `UNPROVEN`. |
| CI gate | GitHub Actions runs on a push or a pull request. | It runs the full verification. The job fails while a law is `DEFEATED` or `UNPROVEN`. |

The gates do nothing in projects that have no Java files and no `LAWS.md` file.

## Supported agents

Each agent has a different hook system. This table shows the gates that each agent can use.

| Agent | Skill folder | Plan gate | Edit note | Stop gate | Gate configuration |
|-------|--------------|-----------|-----------|-----------|--------------------|
| Claude Code | `.claude/skills/` | Yes | Yes | Yes | `.claude/settings.json` |
| Gemini CLI | `.agents/skills/` | Yes | Yes | Yes | `.gemini/settings.json` |
| OpenAI Codex CLI | `.agents/skills/` | No | Yes | Yes | `.codex/hooks.json` |
| GitHub Copilot | `.agents/skills/` | No | Yes | Yes | `.github/hooks/tla-java.json` |
| Cursor | `.agents/skills/` | No | Recorded only | Yes, as a follow-up message | `.cursor/hooks.json` |
| Pi | `.agents/skills/` | No | Yes | Yes | `.pi/extensions/tla-java.ts` |
| OpenCode | `.agents/skills/` | No | Yes | A new prompt when the session is idle | `.opencode/plugins/tla-java.ts` |

All agents except Claude Code read the shared folder `.agents/skills/`.
The installer puts one copy there for these agents.

If an agent has no plan gate, the stop gate also runs TLC. Thus a design bug still stops the agent at the end.

## Requirements

| Item | Version | Use |
|------|---------|-----|
| A supported agent | Current version | Runs the skill and the gates. |
| Node.js | 18 or later | Runs the installer (`npx`). |
| Python | 3.8 or later | Runs `verify.py` and the gates. |
| Java | 11 or later | Runs TLC and the law-tests. |
| Maven or Gradle | Any current version | Builds the project and runs the JUnit 5 law-tests. |

The first run downloads `tla2tools.jar` from GitHub to `~/.cache/tla/`.
If your network blocks GitHub, download the file yourself and set `TLA2TOOLS_JAR`.

## Install

### Install with npx

You do not need to install a package first. `npx` gets the installer from GitHub.

To install the skill for Claude Code for your user, run this command:

```bash
npx github:hexennacht/TLA-Java
```

To install the skill for other agents, use the `--agent` option.
Give one agent, a comma-separated list, or `all`:

```bash
npx github:hexennacht/TLA-Java --agent codex
npx github:hexennacht/TLA-Java --agent claude,cursor,copilot
npx github:hexennacht/TLA-Java --agent all
```

To install the skill in one project, do these steps:

1. Go to the root directory of the project.
2. Run this command:

   ```bash
   npx github:hexennacht/TLA-Java --agent all --project
   ```

You can commit the skill folders. Then your team gets the same skill.

### Turn on the gates for all sessions

To start the gates in all sessions of each agent, add the `--hooks` option:

```bash
npx github:hexennacht/TLA-Java --agent all --project --hooks
```

The installer writes the configuration of each agent (refer to [Supported agents](#supported-agents)).
It keeps your other settings and makes a backup copy of each file that it changes.

> **NOTE:** Claude Code can also start its gates from the skill file. It does this after it uses the skill in a session.

### Installer commands and options

| Command | Description |
|---------|-------------|
| `install` | Install the skill. This is the default command. |
| `verify [options]` | Run `verify.py`. For example: `verify --root . --tla-only`. |
| `approve "NAME" [--root DIR]` | Approve the laws in `verification/LAWS.md`. You must run it in a terminal. |
| `git-hook [--repo DIR] [--uninstall]` | Install or remove the git pre-push gate. |
| `ci [--project DIR] [--force]` | Write the GitHub Actions workflow `.github/workflows/tla-java.yml`. |

| Option | Description |
|--------|-------------|
| `--agent LIST` | The agents: `claude`, `codex`, `cursor`, `copilot`, `gemini`, `pi`, `opencode`, or `all`. The default is `claude`. |
| `--user` | Install for your user. This is the default. |
| `--project [DIR]` | Install into the project in `DIR`. If you do not give `DIR`, the installer uses the current directory. |
| `--hooks` | Also install the gates of each agent. |
| `--opencode-v1` | Write the plugin for OpenCode 1.x. The default plugin is for OpenCode 2.x. |
| `--force` | Replace an installation that exists. |
| `--uninstall` | Remove the gates and the skill for the given agents. |
| `-h`, `--help` | Show the help. |

### Install manually

If you cannot use `npx`, do these steps:

1. Clone this repository.
2. Copy the directory `skills/tla-java` to the skill folder of your agent (refer to [Supported agents](#supported-agents)).
3. For agents other than Claude Code, remove the `hooks:` block from the frontmatter of `SKILL.md`.
4. Optional: to start the gates in all sessions, run this command:

   ```bash
   python3 -I <skill-folder>/scripts/install_hooks.py --agent <agent> --user
   ```

## Approve the laws

A wrong law makes the full proof wrong. Thus you must read and approve the laws before they can be proven.

To approve the laws, do these steps:

1. Read `verification/LAWS.md`. Make sure that each statement is correct and that no law is missing.
2. Go to the root directory of the project.
3. Run this command in your terminal:

   ```bash
   npx github:hexennacht/TLA-Java approve "Your Name"
   ```

4. Examine the list of laws that the command shows.
5. Type `approve`.

The command writes this line below the title of `LAWS.md`:

```markdown
Approved-by: Your Name on 2026-11-30 (sha256: 0ccc9c49...b1978b)
```

The hash is calculated from all laws. If a law changes after the approval, the approval is no longer valid. Then all laws are `UNPROVEN` until you approve them again.

> **CAUTION:** Do not let an agent write the `Approved-by` line. The command does not run without a terminal, so an agent cannot use it. If an agent writes the line, the gates block the plan and the stop until you approve the laws with the command.

To see the approval state, run `verify.py --approval-status`.
To turn off the approval requirement, set `LAW_REQUIRE_APPROVAL=0`.

## Agent-neutral gates

These gates work for all agents and for humans.

### Git pre-push gate

1. Install the skill in the project or for your user.
2. Go to the root directory of the repository.
3. Run this command:

   ```bash
   npx github:hexennacht/TLA-Java git-hook
   ```

The hook runs before each `git push`. If you already have a pre-push hook, the installer keeps it as `pre-push.local`. Your hook runs first.

> **CAUTION:** `git push --no-verify` skips all pre-push hooks. Use the CI gate to make sure that the check always runs.

### CI gate (GitHub Actions)

1. Go to the root directory of the repository.
2. Run this command:

   ```bash
   npx github:hexennacht/TLA-Java ci
   ```

3. Commit the file `.github/workflows/tla-java.yml`.
4. In the branch protection rules of GitHub, make the `laws` check required.

The workflow writes the report to the job summary. It also keeps `verification/report.json` as an artifact.

> **NOTE:** The workflow uses `github:hexennacht/TLA-Java` from the `main` branch. For a repeatable result, change it to a tag or a commit.

## Remove

To remove the skill and its gates, use the same agents and the same scope that you used for the installation:

```bash
npx github:hexennacht/TLA-Java --agent all --uninstall
npx github:hexennacht/TLA-Java --agent all --project --uninstall
npx github:hexennacht/TLA-Java git-hook --uninstall
```

> **NOTE:** All agents except Claude Code use the same folder `.agents/skills/tla-java`. If you remove the skill for one of these agents, the other agents also lose it.

## Use the skill

The agent uses the skill when a task changes Java logic that has state or is critical.
Examples are concurrency, state machines, money, inventory, schedulers, caches, retries, and protocols.
You can also ask for the skill. For example: "Use tla-java to verify the transfer service."

### Procedure

1. **Write the laws.**
   The agent copies `assets/LAWS.template.md` to `verification/LAWS.md`.
   The agent writes the laws from your requirements.
   The agent shows you the laws. It tells you which laws come from your words and which laws it added.
   Read the laws and make sure that they are correct.
   Then approve them (refer to [Approve the laws](#approve-the-laws)).

   > **CAUTION:** A wrong law makes the full proof wrong. Examine each statement carefully.

2. **Prove the plan.**
   The agent writes a TLA+ or PlusCal model of the plan in `verification/spec/`.
   Each law becomes an `INVARIANT` or a `PROPERTY` in the `.cfg` file.
   The agent runs this command until TLC proves all laws:

   ```bash
   python3 -I <skill-folder>/scripts/verify.py --root . --tla-only
   ```

3. **Show the plan.**
   The plan must have a `## Laws` section. This section connects each law to the plan steps that keep the law true.
   If the agent has a plan gate, the gate does the check again before you see the plan.

4. **Prove the code.**
   The agent writes the Java code and the law-tests.
   The name of each law-test method must contain the law ID, for example `law_L1_balanceNeverNegative`.
   The agent runs the full verification:

   ```bash
   python3 -I <skill-folder>/scripts/verify.py --root .
   ```

5. **Read the report.**
   The agent gives a table of the laws and their status.
   The agent also gives the limits of the model, for example "2 threads, balances 0 to 3, 863 distinct states".

### Rules for a law that is not true

- A defeated law means that there is a bug. The agent must repair the plan or the code.
- The agent must not delete, disable, or weaken a law or a law-test.
- The agent must not make the TLA+ model more atomic than the Java code. This can hide a race condition.
- If the agent thinks that a law is wrong, the agent must stop and ask you.

## Law statuses

| Status | Meaning |
|--------|---------|
| `PROVEN` | TLC proved the law (if the law has a TLA+ operator), and all its law-tests passed. |
| `DEFEATED` | TLC found a counterexample, or a law-test failed. The plan or the code is wrong. |
| `UNPROVEN` | There is no TLA+ check or no law-test for the law, a tool did not run, or you did not approve the current laws. |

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
| `LAW_GATE_TIMEOUT` | `850` | The time limit in seconds for the full verification in a gate. |
| `LAW_GATE_MAX_BLOCKS` | `3` | The number of times the stop gate blocks in one session. After this number, the agent can stop, but the gate shows an `UNVERIFIED` warning. |
| `LAW_REQUIRE_APPROVAL` | `1` | Set to `0` to turn off the approval requirement. |
| `TLA_JAVA_ALLOW_UNPROVEN` | (none) | Set to `1` to let the git pre-push gate allow `UNPROVEN` laws. `DEFEATED` laws still block the push. |
| `TLA_JAVA_SKIP` | (none) | Set to `1` to skip the git pre-push gate for one push. The gate shows that the laws were not verified. |

## Example

The folder [examples/entity-demo](examples/entity-demo) has a complete example. A REST API returns an `Entity<T extends User>`, and `User` is a sealed interface that permits only `Student` and `Teacher`. The example has 6 laws, a TLA+ model, and JUnit law-tests. Its README shows how to run the verification and which code changes make which laws DEFEATED.

The npm package does not include the examples.

## Limits

- TLC proves a law only inside the bounds of the model, for example 2 threads and 3 accounts. Larger systems can have bugs that a small model does not show.
- Law-tests give strong evidence, but they are not a mathematical proof.
- The proof is only as good as the laws. Read the laws carefully.
- Only Claude Code and Gemini CLI have a plan gate. For the other agents, the stop gate also runs TLC.
- The Cursor edit note does not go to the model. Cursor only records the edit.
- OpenCode cannot block a stop. The plugin sends a new prompt when the session becomes idle.
- Cursor and GitHub Copilot also read the hooks in `.claude/settings.json`. If you install the Claude Code gates in a project and use these agents, the check can run two times.
- The adapters for Codex, Cursor, Copilot, and Gemini CLI were tested with sample hook data from their documentation. The Pi extension and the OpenCode plugins were tested with a simulated agent API. They were not tested in a live agent session. Please report problems.
- The OpenCode 1.x and 2.x plugin APIs are not compatible. Use `--opencode-v1` for OpenCode 1.x.
- The claude.ai skill upload does not accept the `hooks` field. Use the installer, or remove the field.

## Repository layout

```
bin/install.mjs          The npx installer and CLI (no dependencies)
skills/tla-java/
  SKILL.md               The skill instructions (and the Claude Code hook definitions)
  scripts/verify.py      Runs TLC and the law-tests, and connects the results to the laws
  scripts/law_gate.py    The plan, edit, and stop gates, with an adapter for each agent
  scripts/install_hooks.py
                         Writes or removes the gate configuration of each agent
  scripts/install_git_hook.py
                         Installs or removes the git pre-push gate
  references/            The law format, Java-to-TLA+ mapping, and law-test guide
  assets/                Templates: LAWS.md, a TLA+ model, a TLC configuration, a JUnit law-test
  assets/agents/         The Pi extension and the OpenCode plugins
  assets/ci/             The GitHub Actions workflow
examples/entity-demo/    A complete example project (Student or Teacher entity)
```

## License

This project uses the MIT License. Refer to [LICENSE](LICENSE).
