--------------------------- MODULE RequestToEntity ---------------------------
(***************************************************************************)
(* EntityFactory.fromParams(params) as a state machine.                    *)
(* Every request parameter is absent, invalid (present but blank or not    *)
(* parseable) or valid. TLC starts from every combination, so the decision *)
(* is checked for all 3^5 = 243 kinds of request.                          *)
(*   Decide  : classify the request -> Entity<Student>, Entity<Teacher>,   *)
(*             or InvalidRequest (missing/invalid or ambiguous)          *)
(*   Replace : a later handler step calls entity.withUser(u) with a user   *)
(*             of either kind; a different kind must be rejected (L2)      *)
(***************************************************************************)
EXTENDS FiniteSets

AllParams  == {"studentId", "fullName", "enrollmentYear", "employeeId", "department"}
StudentReq == {"studentId", "fullName", "enrollmentYear"}
TeacherReq == {"employeeId", "fullName", "department"}
States     == {"absent", "invalid", "valid"}
Kinds      == {"Student", "Teacher"}

(* --fair algorithm RequestToEntity {
  variables
    params   \in [AllParams -> States],
    response = [status |-> "pending", kind |-> "none", reason |-> "none"],
    holds    = "none";                      \* runtime class of the entity's user

  define {
    SReady == \A p \in StudentReq : params[p] = "valid"
    TReady == \A p \in TeacherReq : params[p] = "valid"
    Answered == response.status # "pending"

    TypeOK == /\ params \in [AllParams -> States]
              /\ response.status \in {"pending", "ok", "rejected"}
              /\ response.kind \in Kinds \cup {"none"}
              /\ response.reason \in {"none", "missing", "ambiguous"}
              /\ holds \in Kinds \cup {"none"}

    L2_KindStable == response.status = "ok" => holds = response.kind

    L3_StudentWhenOnlyStudentReady ==
      (Answered /\ SReady /\ ~TReady) => (response.status = "ok" /\ response.kind = "Student")

    L4_TeacherWhenOnlyTeacherReady ==
      (Answered /\ TReady /\ ~SReady) => (response.status = "ok" /\ response.kind = "Teacher")

    L5_RejectOtherwise ==
      /\ (Answered /\ SReady = TReady) => (response.status = "rejected" /\ holds = "none")
      /\ (Answered /\ SReady /\ TReady) => response.reason = "ambiguous"
      /\ (Answered /\ ~SReady /\ ~TReady) => response.reason = "missing"

    L6_EveryRequestAnswered == <>Answered
  }

  fair process (api = "api") {
  Decide:
    if (SReady /\ TReady) {
      response := [status |-> "rejected", kind |-> "none", reason |-> "ambiguous"];
    } else if (SReady) {
      response := [status |-> "ok", kind |-> "Student", reason |-> "none"];
      holds := "Student";
    } else if (TReady) {
      response := [status |-> "ok", kind |-> "Teacher", reason |-> "none"];
      holds := "Teacher";
    } else {
      response := [status |-> "rejected", kind |-> "none", reason |-> "missing"];
    };
  Replace:
    if (response.status = "ok") {
      with (k \in Kinds) {
        if (k = holds) { holds := k } else { skip };   \* other kind: withUser throws
      };
    };
  }
} *)
\* BEGIN TRANSLATION
VARIABLES pc, params, response, holds

(* define statement *)
SReady == \A p \in StudentReq : params[p] = "valid"
TReady == \A p \in TeacherReq : params[p] = "valid"
Answered == response.status # "pending"

TypeOK == /\ params \in [AllParams -> States]
          /\ response.status \in {"pending", "ok", "rejected"}
          /\ response.kind \in Kinds \cup {"none"}
          /\ response.reason \in {"none", "missing", "ambiguous"}
          /\ holds \in Kinds \cup {"none"}

L2_KindStable == response.status = "ok" => holds = response.kind

L3_StudentWhenOnlyStudentReady ==
  (Answered /\ SReady /\ ~TReady) => (response.status = "ok" /\ response.kind = "Student")

L4_TeacherWhenOnlyTeacherReady ==
  (Answered /\ TReady /\ ~SReady) => (response.status = "ok" /\ response.kind = "Teacher")

L5_RejectOtherwise ==
  /\ (Answered /\ SReady = TReady) => (response.status = "rejected" /\ holds = "none")
  /\ (Answered /\ SReady /\ TReady) => response.reason = "ambiguous"
  /\ (Answered /\ ~SReady /\ ~TReady) => response.reason = "missing"

L6_EveryRequestAnswered == <>Answered


vars == << pc, params, response, holds >>

ProcSet == {"api"}

Init == (* Global variables *)
        /\ params \in [AllParams -> States]
        /\ response = [status |-> "pending", kind |-> "none", reason |-> "none"]
        /\ holds = "none"
        /\ pc = [self \in ProcSet |-> "Decide"]

Decide == /\ pc["api"] = "Decide"
          /\ IF SReady /\ TReady
                THEN /\ response' = [status |-> "rejected", kind |-> "none", reason |-> "ambiguous"]
                     /\ holds' = holds
                ELSE /\ IF SReady
                           THEN /\ response' = [status |-> "ok", kind |-> "Student", reason |-> "none"]
                                /\ holds' = "Student"
                           ELSE /\ IF TReady
                                      THEN /\ response' = [status |-> "ok", kind |-> "Teacher", reason |-> "none"]
                                           /\ holds' = "Teacher"
                                      ELSE /\ response' = [status |-> "rejected", kind |-> "none", reason |-> "missing"]
                                           /\ holds' = holds
          /\ pc' = [pc EXCEPT !["api"] = "Replace"]
          /\ UNCHANGED params

Replace == /\ pc["api"] = "Replace"
           /\ IF response.status = "ok"
                 THEN /\ \E k \in Kinds:
                           IF k = holds
                              THEN /\ holds' = k
                              ELSE /\ TRUE
                                   /\ holds' = holds
                 ELSE /\ TRUE
                      /\ holds' = holds
           /\ pc' = [pc EXCEPT !["api"] = "Done"]
           /\ UNCHANGED << params, response >>

api == Decide \/ Replace

(* Allow infinite stuttering to prevent deadlock on termination. *)
Terminating == /\ \A self \in ProcSet: pc[self] = "Done"
               /\ UNCHANGED vars

Next == api
           \/ Terminating

Spec == /\ Init /\ [][Next]_vars
        /\ WF_vars(Next)
        /\ WF_vars(api)

Termination == <>(\A self \in ProcSet: pc[self] = "Done")

\* END TRANSLATION
=============================================================================
