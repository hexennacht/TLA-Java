package com.example.school;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import java.lang.reflect.TypeVariable;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Law-tests for verification/LAWS.md. Each test name starts with the law ID.
 *
 * <p>L3-L5 run over every request kind that the TLA+ model checks: each of the 5 required
 * parameters is absent, invalid, or valid (3^5 = 243 combinations), with several concrete
 * values per state.
 */
class EntityLawTest {

    private static final List<String> PARAMS =
            List.of("studentId", "fullName", "enrollmentYear", "employeeId", "department");
    private static final Set<String> STUDENT_REQ = Set.of("studentId", "fullName", "enrollmentYear");
    private static final Set<String> TEACHER_REQ = Set.of("employeeId", "fullName", "department");

    enum S { ABSENT, INVALID, VALID }

    // Concrete values per state. Index i picks a variant so different spellings are covered.
    private static String value(String param, S state, int i) {
        return switch (state) {
            case ABSENT -> null;
            case INVALID -> param.equals("enrollmentYear")
                    ? List.of("", "  ", "abc", "1899", "-5", "99999999999", "20.5").get(i % 7)
                    : List.of("", "   ", "\t").get(i % 3);
            case VALID -> param.equals("enrollmentYear")
                    ? List.of("1900", "2024", " 2025 ").get(i % 3)
                    : List.of("x", param + "-1", " padded ").get(i % 3);
        };
    }

    private static List<S[]> allCombinations() {
        List<S[]> out = new ArrayList<>();
        int n = PARAMS.size();
        int total = (int) Math.pow(3, n);
        for (int code = 0; code < total; code++) {
            S[] c = new S[n];
            int x = code;
            for (int k = 0; k < n; k++) {
                c[k] = S.values()[x % 3];
                x /= 3;
            }
            out.add(c);
        }
        return out;
    }

    private static Map<String, String> request(S[] combo, int variant) {
        Map<String, String> m = new HashMap<>();
        for (int k = 0; k < PARAMS.size(); k++) {
            String v = value(PARAMS.get(k), combo[k], variant + k);
            if (v != null) {
                m.put(PARAMS.get(k), v);
            }
        }
        return m;
    }

    private static boolean ready(S[] combo, Set<String> req) {
        for (int k = 0; k < PARAMS.size(); k++) {
            if (req.contains(PARAMS.get(k)) && combo[k] != S.VALID) {
                return false;
            }
        }
        return true;
    }

    // ---------------------------------------------------------------- L1

    @Test
    void law_L1_userIsSealedToStudentAndTeacher() {
        assertTrue(User.class.isSealed(), "User must be sealed");
        assertEquals(Set.of(Student.class, Teacher.class), Set.of(User.class.getPermittedSubclasses()));
        TypeVariable<?> t = Entity.class.getTypeParameters()[0];
        assertEquals(List.of(User.class), Arrays.asList(t.getBounds()), "Entity<T extends User>");
    }

    @Test
    void law_L1_bothKindsAreHandled() {
        Entity<Student> s = Entity.of(student("S-1"));
        Entity<Teacher> t = Entity.of(teacher("E-1"));
        assertEquals("student", s.type());
        assertEquals("teacher", t.type());
        assertTrue(Entity.describe(s).startsWith("Student "));
        assertTrue(Entity.describe(t).startsWith("Teacher "));
    }

    // ---------------------------------------------------------------- L2

    @Test
    void law_L2_withUserKeepsKind() {
        Entity<Student> s = Entity.of(student("S-1"));
        Entity<Student> s2 = s.withUser(student("S-1").withCredits(10));
        assertEquals(Student.class, s2.kind());
        assertEquals("student", s2.type());
    }

    @Test
    @SuppressWarnings({"unchecked", "rawtypes"})
    void law_L2_rawTypesCannotChangeKind() {
        Entity raw = Entity.of(student("S-1"));
        assertThrows(IllegalArgumentException.class, () -> raw.withUser(teacher("E-1")));
        Entity rawT = Entity.of(teacher("E-1"));
        assertThrows(IllegalArgumentException.class, () -> rawT.withUser(student("S-1")));
        assertEquals(Student.class, raw.kind());
        assertEquals(Teacher.class, rawT.kind());
    }

    @Test
    void law_L2_typeFieldCannotLie() {
        assertThrows(IllegalArgumentException.class, () -> new Entity<>("teacher", student("S-1")));
        assertThrows(IllegalArgumentException.class, () -> new Entity<>("student", teacher("E-1")));
        assertThrows(NullPointerException.class, () -> new Entity<>("student", null));
    }

    // ---------------------------------------------------------------- L3 / L4 / L5

    @Test
    void law_L3_studentWhenOnlyStudentReady() {
        int checked = 0;
        for (S[] c : allCombinations()) {
            if (!(ready(c, STUDENT_REQ) && !ready(c, TEACHER_REQ))) continue;
            for (int v = 0; v < 7; v++) {
                var r = EntityFactory.fromParams(request(c, v));
                assertTrue(r.isValid(), () -> Arrays.toString(c) + " -> " + r);
                Entity<? extends User> e = r.get();
                assertEquals(Student.class, e.kind(), () -> Arrays.toString(c));
                assertEquals("student", e.type());
                checked++;
            }
        }
        assertTrue(checked > 0);
    }

    @Test
    void law_L4_teacherWhenOnlyTeacherReady() {
        int checked = 0;
        for (S[] c : allCombinations()) {
            if (!(ready(c, TEACHER_REQ) && !ready(c, STUDENT_REQ))) continue;
            for (int v = 0; v < 7; v++) {
                var r = EntityFactory.fromParams(request(c, v));
                assertTrue(r.isValid(), () -> Arrays.toString(c) + " -> " + r);
                Entity<? extends User> e = r.get();
                assertEquals(Teacher.class, e.kind(), () -> Arrays.toString(c));
                assertEquals("teacher", e.type());
                checked++;
            }
        }
        assertTrue(checked > 0);
    }

    @Test
    void law_L5_rejectWhenNeitherOrBoth() {
        int both = 0, neither = 0;
        for (S[] c : allCombinations()) {
            boolean sr = ready(c, STUDENT_REQ), tr = ready(c, TEACHER_REQ);
            if (sr != tr) continue;
            for (int v = 0; v < 7; v++) {
                Map<String, String> req = request(c, v);
                var r = EntityFactory.fromParams(req);
                assertTrue(r.isInvalid(), () -> Arrays.toString(c) + " -> " + r);
                InvalidRequest ex = r.getError();
                String msg = String.join("; ", ex.problems());
                assertEquals(400, ex.httpStatus());
                assertFalse(ex.problems().isEmpty());
                if (sr) {
                    assertTrue(ex.ambiguous());
                    assertTrue(msg.contains("ambiguous"));
                    both++;
                } else {
                    assertFalse(ex.ambiguous());
                    // Every non-valid required parameter is named (all of them, not only the first).
                    for (int k = 0; k < PARAMS.size(); k++) {
                        if (c[k] != S.VALID) {
                            assertTrue(msg.contains(PARAMS.get(k)),
                                    PARAMS.get(k) + " not named in: " + msg);
                        }
                    }
                    neither++;
                }
            }
        }
        assertTrue(both > 0 && neither > 0);
    }

    @Test
    void law_L5_nullAndEmptyRequestsAreRejected() {
        assertTrue(EntityFactory.fromParams(null).isInvalid());
        assertTrue(EntityFactory.fromParams(Map.of()).isInvalid());
    }

    // ---------------------------------------------------------------- L6

    @Test
    void law_L6_everyRequestAnswered() {
        long seed = System.nanoTime();
        Random r = new Random(seed);
        List<String> keys = new ArrayList<>(PARAMS);
        keys.addAll(List.of("courses", "subjects", "credits", "unknown"));
        String[] pool = {null, "", " ", "x", "1900", "1899", "0", "-1", "abc", "9".repeat(30),
                "2024", "a,b,,c", ",", "\u0000", "Ünïcødé", "  2000  ", "1e3", "NaN"};
        for (int i = 0; i < 20_000; i++) {
            Map<String, String> m = new HashMap<>();
            for (String k : keys) {
                if (r.nextInt(3) > 0) {
                    m.put(k, pool[r.nextInt(pool.length)]);   // null values count as absent
                }
            }
            try {
                var res = EntityFactory.fromParams(m);
                if (res.isValid()) {
                    assertTrue(res.get().user() instanceof Student || res.get().user() instanceof Teacher);
                } else {
                    assertEquals(400, res.getError().httpStatus());
                    assertFalse(res.getError().problems().isEmpty());
                }
            } catch (RuntimeException thrown) {   // L6: fromParams must never throw
                fail("seed " + seed + ", request " + m + ": threw " + thrown);
            }
        }
    }

    // ---------------------------------------------------------------- helpers

    private static Student student(String id) {
        return new Student(id, "Ana", 2024, List.of("Math"), 0);
    }

    private static Teacher teacher(String id) {
        return new Teacher(id, "Budi", "Science", Set.of("Physics"), 3, new BigDecimal("1000"));
    }
}
