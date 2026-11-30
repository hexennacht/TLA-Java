# Laws: REST response Entity<T> over Student / Teacher

<!-- Required request parameters:
       Student: studentId, fullName, enrollmentYear (an integer >= 1900)
       Teacher: employeeId, fullName, department
     A parameter is "fulfilled" when it is present, not blank, and valid. -->

### L1: Only Student or Teacher
- Statement: The type argument T of Entity<T> can only be Student or Teacher; no other user type can exist (User is sealed and permits exactly Student and Teacher).
- Kind: contract
- TLA+: none
- Java: law_L1_*
- Code: src/main/java/com/example/school/User.java, src/main/java/com/example/school/Entity.java

### L2: Kind never changes
- Statement: In every reachable state, an entity built as a Student holds a Student and an entity built as a Teacher holds a Teacher; replacing the user with the other type is rejected, even through raw types or unchecked casts.
- Kind: invariant
- TLA+: L2_KindStable
- Java: law_L2_*
- Code: src/main/java/com/example/school/Entity.java

### L3: Student when only the Student parameters are fulfilled
- Statement: If all required Student parameters are fulfilled and not all required Teacher parameters are, the response is an Entity<Student> built from those parameters.
- Kind: invariant
- TLA+: L3_StudentWhenOnlyStudentReady
- Java: law_L3_*
- Code: src/main/java/com/example/school/EntityFactory.java

### L4: Teacher when only the Teacher parameters are fulfilled
- Statement: If all required Teacher parameters are fulfilled and not all required Student parameters are, the response is an Entity<Teacher> built from those parameters.
- Kind: invariant
- TLA+: L4_TeacherWhenOnlyTeacherReady
- Java: law_L4_*
- Code: src/main/java/com/example/school/EntityFactory.java

### L5: Rejected when neither or both are fulfilled
- Statement: If neither type has all its required parameters fulfilled, or both types do (ambiguous), fromParams returns Validation.invalid(InvalidRequest) (HTTP 400): the InvalidRequest lists every missing or invalid parameter of both types (all of them, not only the first), or says the request is ambiguous; no entity is returned.
- Kind: invariant
- TLA+: L5_RejectOtherwise
- Java: law_L5_*
- Code: src/main/java/com/example/school/EntityFactory.java, src/main/java/com/example/school/InvalidRequest.java

### L6: Every request gets a defined answer
- Statement: Every request eventually gets exactly one of two answers, as a Vavr Validation: valid(entity) or invalid(InvalidRequest); fromParams throws no exception at all (no NullPointerException, NumberFormatException, ...), whatever the parameters are.
- Kind: property
- TLA+: L6_EveryRequestAnswered
- Java: law_L6_*
- Code: src/main/java/com/example/school/EntityFactory.java
