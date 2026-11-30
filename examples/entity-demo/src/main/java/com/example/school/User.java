package com.example.school;

/**
 * The only user types an {@link Entity} can hold.
 *
 * <p>Student and Teacher share almost no structure, so they do not extend a common base class.
 * The sealed interface is the whole contract: it limits {@code Entity<T extends User>} to exactly
 * these two types (law L1), and it lets a {@code switch} over a User be exhaustive without a
 * {@code default} branch.
 */
public sealed interface User permits Student, Teacher {

    /** A name to show in lists. Each type builds it from its own fields. */
    String displayName();
}
