package com.example.school;

import java.util.Objects;

/**
 * REST response body: one user, either a {@link Student} or a {@link Teacher}.
 *
 * <pre>{@code
 * Entity<? extends User> body = EntityFactory.fromParams(requestParams);   // 200, or 400
 * // JSON: {"type":"student","user":{"studentId":"S-1","fullName":"Ana",...}}
 * }</pre>
 *
 * <p>Immutable. {@code type} is derived from the user, so clients can tell the two shapes apart
 * without inspecting fields.
 *
 * <p>Laws (verification/LAWS.md): L1 - T is only Student or Teacher (User is sealed);
 * L2 - the kind never changes: {@link #withUser} rejects the other type, even through raw types.
 *
 * @param type "student" or "teacher"
 * @param user the user; its class decides {@code type}
 * @param <T> Student or Teacher
 */
public record Entity<T extends User>(String type, T user) {

    public Entity {
        Objects.requireNonNull(user, "user");
        String expected = typeOf(user);
        if (!expected.equals(type)) {
            throw new IllegalArgumentException("type must be \"" + expected + "\" for " + user.getClass().getSimpleName()
                    + ", not \"" + type + "\"");
        }
    }

    public static <T extends User> Entity<T> of(T user) {
        return new Entity<>(typeOf(Objects.requireNonNull(user, "user")), user);
    }

    /** The JSON discriminator. Exhaustive: the compiler checks both cases because User is sealed. */
    public static String typeOf(User user) {
        return switch (user) {
            case Student s -> "student";
            case Teacher t -> "teacher";
        };
    }

    /** Student.class or Teacher.class. Never changes for this entity (L2). */
    public Class<? extends User> kind() {
        return user.getClass();
    }

    /**
     * A copy with another user of the SAME kind (for example after a field change).
     *
     * @throws IllegalArgumentException if {@code newUser} is null or the other kind. Generics are
     *     erased at runtime, so a raw {@code Entity} could otherwise pass a Teacher here.
     */
    public Entity<T> withUser(T newUser) {
        if (newUser == null) {
            throw new IllegalArgumentException("user must not be null");
        }
        if (newUser.getClass() != user.getClass()) {
            throw new IllegalArgumentException("a " + type + " entity cannot hold a "
                    + newUser.getClass().getSimpleName());
        }
        return new Entity<>(type, newUser);
    }

    /** One place to handle both shapes. */
    public static String describe(Entity<? extends User> entity) {
        return switch (entity.user()) {
            case Student s -> "Student %s, enrolled %d, courses %s"
                    .formatted(s.displayName(), s.enrollmentYear(), s.courses());
            case Teacher t -> "Teacher %s, subjects %s".formatted(t.displayName(), t.subjects());
        };
    }
}
