# LAWS.md format and the plan's `## Laws` section

## LAWS.md

`verify.py` and the hooks parse this file. Keep the structure exactly:
a heading `### L<n>: <Name>` per law, then `- Field: value` lines.

```markdown
# Laws: <system name>

### L1: No overdraft
- Statement: For every account a, balance(a) >= 0 in every reachable state.
- Kind: invariant
- TLA+: L1_NoOverdraft
- Java: law_L1_*
- Code: src/main/java/com/acme/bank/Account.java, src/main/java/com/acme/bank/TransferService.java

### L2: Money is conserved
- Statement: The sum of all balances never changes, except by deposit/withdraw of the external amount.
- Kind: invariant
- TLA+: L2_Conservation
- Java: law_L2_*
- Code: src/main/java/com/acme/bank/TransferService.java

### L3: Every transfer completes
- Statement: Every submitted transfer is eventually either committed or rejected (no transfer waits forever).
- Kind: property
- TLA+: L3_EventuallyDone
- Java: law_L3_*
- Code: src/main/java/com/acme/bank/TransferService.java
```

Field rules:

| Field | Required | Notes |
|-------|----------|-------|
| `Statement` | yes | One precise sentence. Quantify ("for every", "in every state", "eventually"). |
| `Kind` | yes | `invariant`, `property` (temporal/liveness), or `contract` (pre/postcondition). |
| `TLA+` | yes for `invariant`/`property` | One or more operator names, comma separated. `TLA+: none` is allowed for `contract` laws that cannot be meaningfully modelled (e.g. pure input validation); they pass `--tla-only` and rely on law-tests alone. |
| `Java` | yes | Law-test method name pattern. The ID must appear in the method name. |
| `Code` | recommended | Comma-separated files (optionally `File.java#method`). Shown as the suspect code when the law is defeated, and used by the edit hook. |

Naming: start TLA+ operators with the law ID (`L1_...`). This makes TLC output
map directly to the law.

### Writing good laws

- Say *what*, not *how*: "no two threads hold the lock at once", not "use a ReentrantLock".
- Every requirement sentence with "must", "never", "always", "only", "at most",
  "eventually" is a law candidate.
- Add the conservation and uniqueness laws people forget: totals preserved,
  IDs unique, no item processed twice, no item lost.
- Add a liveness law for anything that waits (locks, queues, retries, futures).
  A system that does nothing satisfies every safety law.
- Contracts: `Statement: withdraw(x) requires 0 < x <= balance; ensures balance' = balance - x`.

## Approval

Only the user approves the laws. The user runs, in an interactive terminal:

```bash
python3 -I <skill-dir>/scripts/verify.py --root <project> --approve "Their Name"
# or: npx github:hexennacht/TLA-Java approve "Their Name" --root <project>
```

The command lists every law, asks the user to type `approve`, and writes this
line under the title of LAWS.md:

```markdown
Approved-by: Ana Pratiwi on 2026-11-30 (sha256: 0ccc9c49...b1978b)
```

- The hash covers every law block (from the first `### L<n>` heading to the end,
  without the approval line). Any change to a law after approval makes the
  approval stale, and all laws become `UNPROVEN` until the user approves again.
- The command refuses to run without a terminal, so an agent cannot approve.
- An `Approved-by` line written by the agent is treated as forged: the plan and
  stop gates block until the user approves with the command.
- `LAW_REQUIRE_APPROVAL=0` turns the requirement off.

## The plan's `## Laws` section

The ExitPlanMode hook requires a heading named `Laws` in the plan (when plan
text is provided), and requires every law ID from LAWS.md to appear in the
plan. It also rejects IDs that are not in LAWS.md. Recommended layout:

```markdown
## Laws

| Law | Preserved by | How |
|-----|--------------|-----|
| L1 No overdraft | Step 2, Step 4 | balance check and debit happen in one critical section |
| L2 Conservation | Step 4 | debit and credit under both account locks, ordered by id |
| L3 Eventually done | Step 4, Step 5 | lock ordering prevents deadlock; bounded retry |

TLC: `verification/spec/Transfer.tla`, 3 accounts, balances 0..2, 2 workers -
L1, L2, L3 PROVEN (12,431 distinct states).
```
