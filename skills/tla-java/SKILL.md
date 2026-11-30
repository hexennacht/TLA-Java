---
name: tla-java
description: Formal verification of Java code and Java implementation plans against explicit LAWS (invariants, contracts, liveness properties) using TLA+/PlusCal model checking (TLC) plus JUnit law-tests on the real Java code. Use BEFORE finishing a plan or implementation that introduces or modifies stateful or critical Java logic - concurrency (threads, locks, executors, queues), state machines, money/balance/inventory/quota logic, schedulers, caches, retries, or distributed/protocol code - or whenever the user mentions laws, invariants, proofs, TLA+, PlusCal, TLC, formal methods, "prove it is correct", or "make sure there are no bugs". Skip for read-only questions or trivial boilerplate/formatting edits. Works with Claude Code, Codex CLI, Cursor, GitHub Copilot, Gemini CLI, Pi and OpenCode; gates block plans and block stopping while any law is defeated or unproven.
hooks:
  PreToolUse:
    - matcher: "ExitPlanMode"
      hooks:
        - type: command
          command: 'd="${CLAUDE_SKILL_DIR:-}"; for c in "$d" "$CLAUDE_PROJECT_DIR/.claude/skills/tla-java" "$HOME/.claude/skills/tla-java"; do [ -n "$c" ] && [ -f "$c/scripts/law_gate.py" ] && exec python3 -I "$c/scripts/law_gate.py" plan; done; echo "law_gate.py not found" >&2; exit 0'
          timeout: 600
  PostToolUse:
    - matcher: "Write|Edit|MultiEdit"
      hooks:
        - type: command
          command: 'd="${CLAUDE_SKILL_DIR:-}"; for c in "$d" "$CLAUDE_PROJECT_DIR/.claude/skills/tla-java" "$HOME/.claude/skills/tla-java"; do [ -n "$c" ] && [ -f "$c/scripts/law_gate.py" ] && exec python3 -I "$c/scripts/law_gate.py" edit; done; exit 0'
          timeout: 30
  Stop:
    - hooks:
        - type: command
          command: 'd="${CLAUDE_SKILL_DIR:-}"; for c in "$d" "$CLAUDE_PROJECT_DIR/.claude/skills/tla-java" "$HOME/.claude/skills/tla-java"; do [ -n "$c" ] && [ -f "$c/scripts/law_gate.py" ] && exec python3 -I "$c/scripts/law_gate.py" stop; done; echo "law_gate.py not found" >&2; exit 0'
          timeout: 900
---

# TLA+ Java (tla-java)

The core idea: **laws are the source of truth.** A law is a precise statement
that must hold for every possible execution. If any law is defeated, the plan
or the code is wrong - never the other way around. Fix the plan or the code;
never weaken a law or a law-test to make it pass. Only the user may change a
law.

The proof has two layers, following Lamport's approach (Principles and
Specifications of Concurrent Systems):

1. **Design proof (TLA+ / TLC).** Model the plan's algorithm as a TLA+ or
   PlusCal spec. Each law becomes an invariant or temporal property. TLC
   explores every reachable state, so a violated law gives a concrete
   counterexample trace - a bug in the plan before any code exists.
2. **Code proof (law-tests).** Each law also gets one or more Java law-tests
   that exercise the real implementation (exhaustive small inputs,
   property-based random inputs, concurrency stress). A failing law-test means
   the Java code does not implement the verified design - a bug in the code.

`scripts/verify.py` runs both layers and maps every result back to a law ID.
Gates call it automatically, so you cannot finish while a law is defeated or
unproven.

This skill works in any agent that reads Agent Skills. `<skill-dir>` below is
the folder that holds this file (for example `.claude/skills/tla-java` or
`.agents/skills/tla-java`). The gates depend on the agent:

| Agent | Plan gate | Edit note | Stop gate |
|-------|-----------|-----------|-----------|
| Claude Code | yes (ExitPlanMode) | yes | yes |
| Gemini CLI | yes (exit_plan_mode) | yes | yes |
| Codex CLI, GitHub Copilot | no | yes | yes |
| Cursor | no | recorded only | yes (follow-up message) |
| Pi | no | yes | yes (extension) |
| OpenCode | no | yes | re-prompt when idle (plugin) |
| any agent or human | git pre-push hook and CI run the full verification | | |

Where your agent has no plan gate, follow Step 2 anyway: the stop gate also
runs TLC, so a defeated design law still blocks you at the end.

## When to skip

Skip this workflow for read-only questions, documentation/comment tweaks, or
trivial boilerplate (pure DTOs, getters, log messages) where no behavioral
invariant is at stake. For pure input-validation contracts that do not involve
state transitions, use `Kind: contract` with `TLA+: none` so they are verified
by law-tests alone without forcing a pointless TLA+ model.

## Files in the project

```
verification/
  LAWS.md            # the law registry (source of truth) - see references/laws-format.md
  spec/<Name>.tla    # TLA+ / PlusCal model of the design
  spec/<Name>.cfg    # TLC config: CONSTANTS, INIT/NEXT or SPECIFICATION, INVARIANT, PROPERTY
  report.json        # written by verify.py (do not edit by hand; safe to .gitignore)
src/test/java/.../*LawTest.java   # law-tests, method names contain L<n> (e.g. law_L1_...)
```

Templates are in `assets/`. Copy them; do not start from a blank page.

## Workflow

### Step 1 - Write the laws

Before designing anything, write `verification/LAWS.md` from the user's
requirements. Use `assets/LAWS.template.md`. Each law needs:

- an ID (`L1`, `L2`, ...) and a short name,
- a plain-language statement precise enough that a reviewer can say yes/no,
- a kind: `invariant` (always true in every state), `property` (temporal,
  e.g. "every request is eventually answered"), or `contract` (method
  pre/postcondition),
- the TLA+ operator name(s) that express it (or `none` for pure `contract`
  laws verified by Java tests alone),
- the Java law-test name pattern,
- the Java code locations that are responsible for it.

Good laws are about *what* must be true, not *how*. Cover: safety (nothing bad
ever happens), liveness (something good eventually happens), conservation
(totals preserved), and boundary conditions. A wrong law makes the whole proof
useless, so the user must approve the laws:

- Show the laws to the user. Say which ones come straight from their words and
  which ones you added, and ask the questions that decide the unclear ones.
- Ask the user to approve them by running, in their own terminal:
  `python3 -I <skill-dir>/scripts/verify.py --root <project> --approve "Their Name"`
  (or `npx github:hexennacht/TLA-Java approve "Their Name"`). This writes an
  `Approved-by: <name> on <date> (sha256: ...)` line with a hash of every law.
- Never write or edit the `Approved-by` line yourself. The command refuses to
  run without a terminal, and the gates treat an approval written by the agent
  as forged and block.
- Until the laws are approved, and again after any change to a law, every law
  is `UNPROVEN`, so plans and stops are blocked. You can still run TLC and the
  law-tests to make progress; the results are shown, but they do not count.

### Step 2 - Prove the plan (before you present it)

1. Model the plan's algorithm in `verification/spec/`. Read
   `references/java-to-tla.md` for how Java concepts map to TLA+ (fields ->
   variables, each atomic region -> one step, threads -> processes,
   `synchronized`/CAS -> atomic actions, unsynchronized read-modify-write ->
   two separate steps). Choose the grain of atomicity to match what the Java
   code will really do; a model that is more atomic than the code proves
   nothing.
2. Name each TLA+ law operator with its law ID, e.g. `L1_NoOverdraft`,
   `L3_EventuallyServed`, and list them under `INVARIANT` / `PROPERTY` in the
   `.cfg`. Always include a `TypeOK` invariant too (any violated `TypeOK` fails
   verification).
3. Keep the model small but meaningful (2-3 threads, small value ranges).
4. Run: `python3 -I <skill-dir>/scripts/verify.py --root . --tla-only`
5. If a law is defeated, read the counterexample trace, fix the *plan*, update
   the model, and run again. Repeat until every law is `PROVEN`.
6. The plan text must contain a `## Laws` section that lists every law ID and
   which plan step(s) establish or preserve it, plus the TLC result. Use the
   format in `references/laws-format.md`.

Where the agent has a plan gate, it re-checks all of this and denies the plan
if a law is missing from the plan, unknown, unmodelled, or defeated.

### Step 3 - Prove the code (before finishing)

1. Implement the plan.
2. Write law-tests (see `references/law-tests.md` and
   `assets/LawTest.template.java`). Every law needs at least one test whose
   method name contains its ID: `law_L1_balanceNeverNegative`. Test the real
   classes, not mocks of them. For concurrency laws, use many threads and many
   iterations, and check the law after every operation where possible.
3. Add runtime checks (`assert` or explicit `IllegalStateException`) for
   invariants at the points the TLA+ model says they must hold.
4. Run: `python3 -I <skill-dir>/scripts/verify.py --root .`
5. For every `DEFEATED` law, the report shows the failing test, the stack
   frames in production code, and the code locations from `LAWS.md`. That code
   is incorrect. Fix it and run again.

The stop gate runs the full verification. While any law is `DEFEATED` or
`UNPROVEN`, it blocks you from finishing and tells you which law and where.

### Step 4 - Report

Finish with a short verification table:

| Law | Statement | TLC | Law-tests | Status |
|-----|-----------|-----|-----------|--------|

Then state the model bounds and distinct states checked from `verify.py` (e.g.
"2 threads, balances 0..3, 12,431 distinct states") so the user knows the
limits of the proof. A TLC proof is exhaustive only inside those bounds;
law-tests are evidence, not a mathematical proof. Say this plainly.

## Rules for a defeated law

- A defeated law means a bug. Find it from the counterexample or stack trace.
- Do not delete, skip (`@Disabled`), weaken, or rename a law-test to pass.
- Do not edit a law's statement or remove it from `LAWS.md` or the `.cfg`.
  If you believe the law itself is wrong, stop and ask the user. Explain the
  counterexample and why you think the law is wrong.
- Do not make the TLA+ model more atomic than the Java code to hide a race.

## Statuses

| Status | Meaning |
|--------|---------|
| `PROVEN` | TLC checked it (if modelled in TLA+) and all its law-tests passed |
| `DEFEATED` | TLC found a counterexample or a law-test failed - plan/code is wrong |
| `UNPROVEN` | No TLA+ check and/or no law-test exists, a tool could not run, or the user has not approved the current laws |

## Setup notes

- Claude Code: the hooks in this file's frontmatter are active once the skill
  is invoked. Other agents ignore them.
- To run the gates in EVERY session of an agent:
  `python3 -I <skill-dir>/scripts/install_hooks.py --agent <claude|codex|cursor|copilot|gemini|pi|opencode> --user`
  (or `--project <dir>`; `--uninstall` removes them).
- Agent-neutral gates: `scripts/install_git_hook.py` (git pre-push) and
  `assets/ci/tla-java.yml` (GitHub Actions).
- Approval: `LAW_REQUIRE_APPROVAL=0` turns the approval requirement off (for
  example for a demo). `verify.py --approval-status` prints the state.
- TLC: `verify.py` uses `$TLA2TOOLS_JAR`, common local paths, or downloads
  `tla2tools.jar` to `~/.cache/tla/` on first use (set `$TLA2TOOLS_SHA256` to
  enforce checksum verification). Java 11+ is required.
- PlusCal: if a `.tla` file contains `--algorithm` or `--fair algorithm`,
  `verify.py` runs the PlusCal translator before TLC.
- Build: Maven (`pom.xml`, prefers `./mvnw`) or Gradle (`build.gradle[.kts]`,
  prefers `./gradlew`, uses `cleanTest test` to avoid stale UP-TO-DATE caches).
  Law-test results are read from JUnit XML reports.
- Read-only sessions in Java repos without `verification/LAWS.md` are ignored
  by the stop gate; it only requires `LAWS.md` when Java files were edited.
- The stop gate allows stopping after 3 consecutive blocked attempts in one
  session to prevent an endless loop. In that case it adds a loud `UNVERIFIED`
  warning; report it to the user, never hide it.
