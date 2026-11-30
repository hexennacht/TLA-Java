package com.example.school;

import java.util.List;
import java.util.Objects;

/** A student. Immutable: change it by creating a new value (see {@link Entity#withUser}). */
public record Student(
        String studentId,
        String fullName,
        int enrollmentYear,
        List<String> courses,
        int credits) implements User {

    public Student {
        Objects.requireNonNull(studentId, "studentId");
        Objects.requireNonNull(fullName, "fullName");
        if (enrollmentYear < 1900) {
            throw new IllegalArgumentException("enrollmentYear must be >= 1900: " + enrollmentYear);
        }
        if (credits < 0) {
            throw new IllegalArgumentException("credits must be >= 0: " + credits);
        }
        courses = List.copyOf(courses); // defensive, immutable copy
    }

    @Override
    public String displayName() {
        return fullName + " (" + studentId + ")";
    }

    public Student withCredits(int newCredits) {
        return new Student(studentId, fullName, enrollmentYear, courses, newCredits);
    }

    public Student enrol(String course) {
        var updated = new java.util.ArrayList<>(courses);
        updated.add(course);
        return new Student(studentId, fullName, enrollmentYear, updated, credits);
    }
}
