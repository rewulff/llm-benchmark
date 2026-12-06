# Rescore note (2026-12-06)

`summary.json` and `matrix.log` say 8/10. One of the two failures is an oracle false negative:
a5-long-edit fixed `calculate_discount` correctly as `price * (100.0 - percentage) / 100.0`,
which the oracle's grep pattern did not accept (it expected `100` without `.0`). The oracle
now has a behaviour check as fallback (Arbeitsverzeichnis, `fixtures/a5-long-edit/oracle.sh`);
re-run on this output: 8/8 bugs fixed.

Rescored result: 9/10. The remaining failure, v6-custom-constraint, is real (31 instead of 32;
the gap rule is applied to the first value) and the same mistake as in run1.
