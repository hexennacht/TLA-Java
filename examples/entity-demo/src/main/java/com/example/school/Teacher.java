package com.example.school;

import java.math.BigDecimal;
import java.util.Objects;
import java.util.Set;

/** A teacher. Immutable: change it by creating a new value (see {@link Entity#withUser}). */
public record Teacher(
        String employeeId,
        String fullName,
        String department,
        Set<String> subjects,
        int yearsOfService,
        BigDecimal monthlySalary) implements User {

    public Teacher {
        Objects.requireNonNull(employeeId, "employeeId");
        Objects.requireNonNull(fullName, "fullName");
        Objects.requireNonNull(department, "department");
        Objects.requireNonNull(monthlySalary, "monthlySalary");
        if (yearsOfService < 0) {
            throw new IllegalArgumentException("yearsOfService must be >= 0: " + yearsOfService);
        }
        if (monthlySalary.signum() < 0) {
            throw new IllegalArgumentException("monthlySalary must be >= 0: " + monthlySalary);
        }
        subjects = Set.copyOf(subjects); // defensive, immutable copy
    }

    @Override
    public String displayName() {
        return fullName + ", " + department;
    }

    public Teacher withYearsOfService(int years) {
        return new Teacher(employeeId, fullName, department, subjects, years, monthlySalary);
    }
}
