# Example: Entity over Student or Teacher

This example shows the full tla-java procedure on a small Java project. A REST API returns one user. The user is a `Student` or a `Teacher`, and the two types have very different fields. The request parameters decide which type the API returns.

## The design

- `User` is a sealed interface. It permits only `Student` and `Teacher`.
- `Entity<T extends User>(String type, T user)` is the response body. `type` is `"student"` or `"teacher"`, and the user object decides it.
- `EntityFactory.fromParams(Map<String,String>)` returns a Vavr `Validation<InvalidRequest, Entity<? extends User>>`. It never throws.

| Request | Result |
|---|---|
| Only the Student parameters are complete (`studentId`, `fullName`, `enrollmentYear` >= 1900) | `valid(Entity<Student>)` |
| Only the Teacher parameters are complete (`employeeId`, `fullName`, `department`) | `valid(Entity<Teacher>)` |
| Neither type is complete | `invalid(InvalidRequest)` (HTTP 400), with every missing or invalid parameter |
| Both types are complete | `invalid(InvalidRequest)` (HTTP 400), "ambiguous" |

A parameter is complete when it is present, not blank, and valid.

## The laws

The laws are in [verification/LAWS.md](verification/LAWS.md).

| Law | Statement (short) | TLA+ | Law-tests |
|---|---|---|---|
| L1 | Only Student or Teacher | none (Java only) | `law_L1_*` |
| L2 | The kind of an entity never changes | `L2_KindStable` | `law_L2_*` |
| L3 | Student when only the Student parameters are complete | `L3_StudentWhenOnlyStudentReady` | `law_L3_*` |
| L4 | Teacher when only the Teacher parameters are complete | `L4_TeacherWhenOnlyTeacherReady` | `law_L4_*` |
| L5 | Rejected when neither or both are complete | `L5_RejectOtherwise` | `law_L5_*` |
| L6 | Every request gets a defined answer | `L6_EveryRequestAnswered` | `law_L6_*` |

The TLA+ model, [verification/spec/RequestToEntity.tla](verification/spec/RequestToEntity.tla), starts from every combination of the 5 required parameters. Each parameter is absent, invalid, or valid, so the model checks 3^5 = 243 kinds of request. The law-tests use the same 243 combinations with different values, and L6 sends 20,000 random requests.

## Run the verification

Requirements: Java 21, Maven, Python 3, and the TLA+ tools (refer to the main [README](../../README.md#requirements)).

```
cd examples/entity-demo
python3 -I ../../skills/tla-java/scripts/verify.py --root .
```

The laws in this example are not approved. Thus all laws show UNPROVEN, even when TLC and all the tests pass. This is correct. To see PROVEN, approve the laws in your terminal and type `approve` when the command asks:

```
python3 -I ../../skills/tla-java/scripts/verify.py --root . --approve "Your Name"
```

Do not commit the approval line from this example. Each person who reads the laws approves them.

## Expected result

```
APPROVAL: MISSING - the user has not approved these laws
[UNPROVEN] L1: Only Student or Teacher   TLC=none (java-only)  tests=2 passed
[UNPROVEN] L2: Kind never changes   TLC=ok  tests=3 passed
[UNPROVEN] L3: Student when only the Student parameters are fulfilled   TLC=ok  tests=1 passed
[UNPROVEN] L4: Teacher when only the Teacher parameters are fulfilled   TLC=ok  tests=1 passed
[UNPROVEN] L5: Rejected when neither or both are fulfilled   TLC=ok  tests=2 passed
[UNPROVEN] L6: Every request gets a defined answer   TLC=ok  tests=1 passed
TLC COVERAGE:
  RequestToEntity.tla: 729 distinct states, diameter 3 (ok)
```

## Try a bug

Make one of these changes, then run the verification again. The law that the change breaks becomes DEFEATED.

| Change | Defeated laws |
|---|---|
| In `EntityFactory.fromParams`, change `if (student.isValid() && teacher.isValid())` to `if (false)` | L5 |
| In `EntityFactory.enrollmentYear`, remove the `catch (NumberFormatException e)` block | L4, L5, L6 |
| In `EntityFactory.student`, use `flatMap` (stops at the first error) instead of `Validation.combine` | L5 |
| In `Entity`, remove the kind check in `withUser` and the `type` check in the constructor | L2 |

You can also break the design. In `RequestToEntity.tla`, remove the first `if (SReady /\ TReady)` branch of `Decide`, so that Student always wins. TLC then gives a counterexample for `L5_RejectOtherwise`.
