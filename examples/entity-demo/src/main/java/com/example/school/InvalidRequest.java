package com.example.school;

import java.util.List;

/**
 * Why a request cannot become an entity. Return it as the HTTP 400 body.
 *
 * @param problems human-readable reasons, never empty
 * @param ambiguous true when the request fulfils the required parameters of both Student and Teacher
 */
public record InvalidRequest(List<String> problems, boolean ambiguous) {

    public InvalidRequest {
        problems = List.copyOf(problems);
        if (problems.isEmpty()) {
            throw new IllegalArgumentException("problems must not be empty");
        }
    }

    static InvalidRequest ambiguousRequest() {
        return new InvalidRequest(List.of(
                "ambiguous request: it fulfils the required parameters of both Student "
                        + "(studentId, fullName, enrollmentYear) and Teacher (employeeId, fullName, department); "
                        + "send the parameters of only one type"), true);
    }

    static InvalidRequest notFulfilled(Iterable<String> asStudent, Iterable<String> asTeacher) {
        return new InvalidRequest(List.of(
                "as Student: " + String.join(", ", asStudent),
                "as Teacher: " + String.join(", ", asTeacher)), false);
    }

    public int httpStatus() {
        return 400;
    }
}
