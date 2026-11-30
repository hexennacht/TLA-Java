# Law-tests: proving the Java code obeys the laws

A law-test checks one law on the **real** implementation. TLC proved the
design; law-tests check that the code is that design.

## Naming (required)

The law ID must be in the test **method** name: `law_L2_moneyIsConserved`.
A test may cover several laws: `law_L1_L2_randomTransfers`. `verify.py`
maps results by this name. Skipped or `@Disabled` tests do not count.

## Kinds of law-test

1. **Exhaustive small-scope** - loop over all inputs in a small range (the
   same bounds as the TLA+ model). This is the strongest code-level check.
2. **Property-based / randomized** - thousands of random operation sequences
   with a fixed seed (print the seed on failure). Use jqwik if the project
   already has it; otherwise a plain `java.util.Random` loop in JUnit 5 is fine.
3. **Concurrency stress** - N threads (more than cores), a start latch so they
   collide, many iterations, then check the law. Repeat the whole scenario
   (e.g. 200 rounds). Add `Thread.yield()` hooks or a randomized scheduler if the race is narrow.
4. **Contract tests** - for `contract` laws: valid inputs give the
   postcondition; inputs that break the precondition are rejected.
5. **Liveness tests** - use `assertTimeoutPreemptively` so a deadlock or
   lost wake-up fails the test instead of hanging the build.

## Rules

- Check the law after **every** operation when you can, not only at the end.
  A law that is broken and then repaired is still defeated.
- Do not mock the class under test. Mocks prove nothing about the real code.
- Put the assertion message in law terms:
  `"L1 violated: account a2 balance -3 after transfer #17"`.
- If a law-test fails, the code is wrong. Fix the code. Do not loosen the
  assertion, reduce the iterations, or add retries to the test.
- A flaky concurrency law-test is not "flaky" - it is a race that sometimes
  shows. Treat it as defeated.

## Build setup

JUnit 5 with Maven Surefire or Gradle `test` writes the XML reports that
`verify.py` reads (`target/surefire-reports`, `build/test-results`). Enable
Java assertions for tests so runtime `assert` checks fire:

- Maven: Surefire enables `-ea` by default (`enableAssertions` = true).
- Gradle: `tasks.test { useJUnitPlatform(); jvmArgs("-ea") }`.
