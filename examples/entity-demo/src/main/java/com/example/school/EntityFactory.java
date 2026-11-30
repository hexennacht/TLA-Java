package com.example.school;

import io.vavr.collection.Seq;
import io.vavr.control.Validation;
import java.math.BigDecimal;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;

/**
 * Builds the REST response entity from request parameters.
 *
 * <pre>{@code
 * EntityFactory.fromParams(params).fold(
 *     bad    -> ResponseEntity.status(bad.httpStatus()).body(bad),   // 400
 *     entity -> ResponseEntity.ok(entity));                          // 200
 * }</pre>
 *
 * <p>Required parameters (a parameter is fulfilled when present, not blank, and valid):
 * <ul>
 *   <li>Student: {@code studentId}, {@code fullName}, {@code enrollmentYear} (integer >= 1900)</li>
 *   <li>Teacher: {@code employeeId}, {@code fullName}, {@code department}</li>
 * </ul>
 * Optional: {@code courses} (Student) and {@code subjects} (Teacher), comma-separated.
 *
 * <p>Laws (verification/LAWS.md), modelled in verification/spec/RequestToEntity.tla:
 * L3 only Student fulfilled -> valid(Entity&lt;Student&gt;); L4 only Teacher fulfilled ->
 * valid(Entity&lt;Teacher&gt;); L5 neither or both -> invalid(InvalidRequest), listing every problem;
 * L6 fromParams never throws.
 */
public final class EntityFactory {

    public static final int MIN_ENROLLMENT_YEAR = 1900;

    private EntityFactory() {}

    /**
     * @param params request parameters (query string or form); null map or null values count as absent
     * @return valid(Entity&lt;Student&gt; or Entity&lt;Teacher&gt;), or invalid(InvalidRequest). Never throws.
     */
    public static Validation<InvalidRequest, Entity<? extends User>> fromParams(Map<String, String> params) {
        Map<String, String> p = params == null ? Map.of() : params;
        Validation<Seq<String>, Student> student = student(p);
        Validation<Seq<String>, Teacher> teacher = teacher(p);

        if (student.isValid() && teacher.isValid()) {                          // L5 (both)
            return Validation.invalid(InvalidRequest.ambiguousRequest());
        }
        if (student.isValid()) {                                               // L3
            return Validation.valid(Entity.of(student.get()));
        }
        if (teacher.isValid()) {                                               // L4
            return Validation.valid(Entity.of(teacher.get()));
        }
        return Validation.invalid(                                             // L5 (neither)
                InvalidRequest.notFulfilled(student.getError(), teacher.getError()));
    }

    /** Collects every Student problem, not only the first (Validation.combine accumulates errors). */
    private static Validation<Seq<String>, Student> student(Map<String, String> p) {
        return Validation.combine(required(p, "studentId"), required(p, "fullName"), enrollmentYear(p))
                .ap((id, name, year) -> new Student(id, name, year, list(p.get("courses")), 0));
    }

    private static Validation<Seq<String>, Teacher> teacher(Map<String, String> p) {
        return Validation.combine(required(p, "employeeId"), required(p, "fullName"), required(p, "department"))
                .ap((id, name, dept) -> new Teacher(id, name, dept,
                        new LinkedHashSet<>(list(p.get("subjects"))), 0, BigDecimal.ZERO));
    }

    private static Validation<String, String> required(Map<String, String> p, String name) {
        String v = p.get(name);
        if (v == null) {
            return Validation.invalid(name + " is missing");
        }
        if (v.isBlank()) {
            return Validation.invalid(name + " is blank");
        }
        return Validation.valid(v.strip());
    }

    private static Validation<String, Integer> enrollmentYear(Map<String, String> p) {
        return required(p, "enrollmentYear").flatMap(v -> {
            try {
                int y = Integer.parseInt(v);
                return y >= MIN_ENROLLMENT_YEAR
                        ? Validation.valid(y)
                        : Validation.invalid("enrollmentYear must be >= " + MIN_ENROLLMENT_YEAR + ": " + v);
            } catch (NumberFormatException e) {
                return Validation.invalid("enrollmentYear is not an integer: " + v);
            }
        });
    }

    private static List<String> list(String csv) {
        if (csv == null || csv.isBlank()) {
            return List.of();
        }
        return Arrays.stream(csv.split(",")).map(String::strip).filter(s -> !s.isEmpty()).toList();
    }
}
