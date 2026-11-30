------------------------------- MODULE Transfer -------------------------------
(***************************************************************************)
(* Template: concurrent money transfer, modelled at the grain of atomicity *)
(* of the Java code (TransferService.transfer). Each label is a point where*)
(* another thread may run. Laws are operators named L<n>_..., checked by   *)
(* Transfer.cfg. Copy into verification/spec/ and adapt.                   *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS N, Workers, InitBalance, Amount

Accounts == 1..N

(* --fair algorithm Transfer {
  variables
    balance = [a \in Accounts |-> InitBalance];
    owner   = [a \in Accounts |-> "none"];       \* who holds each account's lock

  define {
    RECURSIVE SumOver(_)
    SumOver(S) == IF S = {} THEN 0
                  ELSE LET a == CHOOSE x \in S : TRUE IN balance[a] + SumOver(S \ {a})
    Total    == InitBalance * N
    InFlight == Cardinality({w \in Workers : pc[w] = "Credit"}) * Amount  \* debited, not yet credited

    TypeOK ==
      /\ balance \in [Accounts -> Int]
      /\ owner \in [Accounts -> Workers \cup {"none"}]
    L1_NoOverdraft  == \A a \in Accounts : balance[a] >= 0
    L2_Conservation == SumOver(Accounts) + InFlight = Total
    L3_AllFinish    == <>(\A w \in Workers : pc[w] = "Done")
  }

  fair process (w \in Workers)
    variables from = 1, to = 1;
  {
  Pick:
    with (f \in Accounts; t \in Accounts \ {f}) { from := f; to := t };
  LockFirst:   \* Java: synchronized (lower-id account) - locks taken in id order
    await owner[IF from < to THEN from ELSE to] = "none";
    owner[IF from < to THEN from ELSE to] := self;
  LockSecond:  \* Java: nested synchronized (higher-id account)
    await owner[IF from < to THEN to ELSE from] = "none";
    owner[IF from < to THEN to ELSE from] := self;
  Debit:       \* check-and-debit inside both locks
    if (balance[from] >= Amount) {
      balance[from] := balance[from] - Amount;
  Credit:
      balance[to] := balance[to] + Amount;
    };
  Unlock:
    owner[from] := "none" || owner[to] := "none";
  }
} *)
\* BEGIN TRANSLATION
\* END TRANSLATION
=============================================================================
