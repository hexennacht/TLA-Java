# Modelling Java in TLA+ / PlusCal

The model must allow **every behavior the Java code can have**. If the model
is more atomic or more deterministic than the code, TLC proves a different
program. The key choice is the *grain of atomicity*: what happens in one step.

## Mapping table

| Java | TLA+ / PlusCal |
|------|----------------|
| Field / shared object state | `VARIABLE` (functions for collections: `balance \in [Accounts -> Nat]`) |
| Local variable | PlusCal process-local `variables`, or a per-process function `pc`-style |
| Thread / executor task / request handler | PlusCal `process (w \in Workers)` |
| `synchronized` block, `lock()..unlock()` region, `AtomicX.compareAndSet` | one labelled step (one action) |
| Plain read-modify-write (`x++`, `if (b >= n) b -= n` without a lock) | **separate** labels: read into a local, then write |
| `volatile` read or write | one step per access |
| Non-volatile field shared without a lock | treat each access as its own step; Java may also reorder, so prefer to flag it as a bug |
| `wait()/notify()`, `Condition.await` | `await <condition>;` (models a blocked thread) |
| `BlockingQueue.put/take` | `await Len(q) < Cap; q := Append(q, x)` / `await q # <<>>; ...` |
| Exceptions / failure paths | `either { normal path } or { failure path }` |
| Nondeterministic input | `with (x \in Values) { ... }` or `x \in S` in Init |
| Retries, timeouts | bounded counter + `either` branch; never unbounded in the model |
| Message passing / network | a set or bag of messages; delivery as a separate step; loss/dup as `either` |

Labels in PlusCal mark where other processes may interleave. Put a label
everywhere the Java code can be interrupted between two shared accesses.

## Laws as TLA+ operators

```tla
TypeOK          == balance \in [Accounts -> Int]
L1_NoOverdraft  == \A a \in Accounts : balance[a] >= 0                     \* INVARIANT
L2_Conservation == Sum(balance) = Total                                    \* INVARIANT
L3_EventuallyDone == \A t \in Transfers : (status[t] = "pending") ~> (status[t] \in {"ok","rejected"})  \* PROPERTY
```

- Invariants are state predicates: list under `INVARIANT` in the `.cfg`.
- Temporal laws (`[]`, `<>`, `~>`) go under `PROPERTY`, and the spec needs
  fairness or they fail trivially. PlusCal: `fair process`, or `--fair algorithm`.
  Plain TLA+: `Spec == Init /\ [][Next]_vars /\ WF_vars(Next)`.
- Contracts: model each method as an action; check the postcondition as an
  action property `L4_WithdrawPost == [][Withdraw => balance' = ...]_vars`
  (under `PROPERTY`), or as an invariant over a ghost "last result" variable.

## The .cfg file

```
SPECIFICATION Spec
CONSTANTS
  Accounts = {a1, a2, a3}
  Workers  = {w1, w2}
  MaxBal   = 2
INVARIANT TypeOK L1_NoOverdraft L2_Conservation
PROPERTY L3_EventuallyDone
```

Add `CHECK_DEADLOCK FALSE` only when the algorithm is supposed to terminate
(Euclid-style). For servers and protocols, a deadlock is a bug - keep it on.

## Keep the state space finite and small

- 2-3 processes and tiny value ranges find nearly all concurrency bugs.
- Bound sequences and counters with a `CONSTRAINT` (`Len(q) <= 3`).
- If TLC runs longer than a few minutes, shrink the constants, do not drop laws.

## TLC quirks (from the hyperbook)

- TLC finds a variable's value from the first `v = e` or `v \in e` it meets.
  Write `b = 1`, not `1 = b`, in Init and for primed variables in Next.
- Arithmetic needs `EXTENDS Integers` (or `Naturals`); sequences need `EXTENDS Sequences`.
- Read a counterexample from the top: it is a behavior (state 1, state 2, ...);
  the last state breaks the law. Map each step's `pc` label back to the Java line.

## Translating a counterexample into a Java bug

1. Find the last action before the bad state - that is the step that broke the law.
2. Find the label of that step in the model and the Java line it stands for.
3. Ask: which other process's earlier step made the precondition stale? That
   interleaving is the race; the fix is usually a wider atomic region, an
   ordering rule, or a re-check after acquiring the lock.
