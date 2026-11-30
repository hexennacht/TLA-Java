package com.example.bank;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

/**
 * Law-tests for verification/LAWS.md. Each method name contains the law ID(s) it proves.
 * These tests run the REAL classes. A failure means the code is incorrect - fix the code,
 * not the test.
 */
class TransferLawTest {

    private static final int ROUNDS = 200;
    private static final int THREADS = 8;
    private static final int OPS_PER_THREAD = 500;
    // Thread scheduling, not the seed, decides the interleaving, so a fixed seed does not make a
    // concurrency failure reproducible; it only shrinks coverage. Use a fresh seed per run (printed
    // in every failure message) and pass -Dlaw.seed=... to replay the same operation sequences.
    private static final long BASE_SEED = Long.getLong("law.seed", System.nanoTime());

    /** L1 + L2, single-threaded, exhaustive over the same small bounds as the TLA+ model. */
    @Test
    void law_L1_L2_exhaustiveSmallScope() {
        for (int balance = 0; balance <= 3; balance++) {
            for (int amount = 0; amount <= 4; amount++) {
                Bank bank = new Bank(3, balance);
                long total = bank.total();
                bank.transfer(0, 1, amount);
                for (int a = 0; a < 3; a++) {
                    assertTrue(bank.balance(a) >= 0,
                        "L1 violated: account " + a + " = " + bank.balance(a)
                            + " after transfer of " + amount + " from balance " + balance);
                }
                assertEquals(total, bank.total(), "L2 violated: total changed");
            }
        }
    }

    /** L1 + L2 under contention: many threads, random transfers, L1 checked after every operation. */
    @Test
    void law_L1_L2_concurrentRandomTransfers() throws Exception {
        for (int round = 0; round < ROUNDS; round++) {
            long seed = BASE_SEED + round;
            Bank bank = new Bank(4, 10);
            long total = bank.total();
            runConcurrently(bank, new Random(seed), seed, round, true);
            for (int a = 0; a < 4; a++) {
                assertTrue(bank.balance(a) >= 0,
                    "L1 violated in round " + round + " (seed " + seed + "): account " + a + " = " + bank.balance(a));
            }
            assertEquals(total, bank.total(), "L2 violated in round " + round + " (seed " + seed + ")");
        }
    }

    /** L3: every transfer finishes - a deadlock fails the test instead of hanging the build. */
    @Test
    void law_L3_allTransfersFinish() {
        assertTimeoutPreemptively(Duration.ofSeconds(20), () -> {
            for (int round = 0; round < 50; round++) {
                long seed = BASE_SEED + round;
                // checkL1 = false: this test proves L3 only, so an L1 bug does not make L3 inconclusive
                runConcurrently(new Bank(2, 5), new Random(seed), seed, round, false); // 2 accounts = max contention
            }
        });
    }

    private static void runConcurrently(Bank bank, Random rnd, long seed, int round, boolean checkL1)
            throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(THREADS);
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<?>> futures = new ArrayList<>();
            int n = bank.size();
            for (int t = 0; t < THREADS; t++) {
                long s = rnd.nextLong();
                futures.add(pool.submit(() -> {
                    Random r = new Random(s);
                    start.await();
                    for (int i = 0; i < OPS_PER_THREAD; i++) {
                        int from = r.nextInt(n);
                        int to = (from + 1 + r.nextInt(n - 1)) % n;
                        bank.transfer(from, to, 1 + r.nextInt(3));
                        // Check L1 after every operation, not only at the end
                        if (checkL1) {
                            assertTrue(bank.balance(from) >= 0,
                                "L1 violated mid-run in round " + round + " (seed " + seed
                                    + "): account " + from + " = " + bank.balance(from));
                        }
                    }
                    return null;
                }));
            }
            start.countDown();
            for (Future<?> f : futures) {
                f.get();
            }
            pool.shutdown();
            assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS), "L3 violated: workers did not finish");
        } finally {
            pool.shutdownNow();
        }
    }
}
