# Laws: <system name>

<!-- Source of truth. Only the user may change what a law says.
     Only the user approves: they run `verify.py --approve "Name"` in a terminal, which writes an
     "Approved-by: ... (sha256: ...)" line here. The agent must never write that line.
     Format: see references/laws-format.md. One '### L<n>: Name' heading per law. -->

### L1: <short name of a safety law>
- Statement: <For every ..., ... holds in every reachable state.>
- Kind: invariant
- TLA+: L1_<Name>
- Java: law_L1_*
- Code: src/main/java/<path>/<Class>.java

### L2: <short name of a conservation / uniqueness law>
- Statement: <The total of ... never changes. / No ... is processed twice.>
- Kind: invariant
- TLA+: L2_<Name>
- Java: law_L2_*
- Code: src/main/java/<path>/<Class>.java

### L3: <short name of a liveness law>
- Statement: <Every ... that starts is eventually ... (nothing waits forever).>
- Kind: property
- TLA+: L3_<Name>
- Java: law_L3_*
- Code: src/main/java/<path>/<Class>.java
