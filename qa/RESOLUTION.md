# Resolution of the bug report

The reports in this folder describe commit `2f96d2d`. All five issues were reproduced, then checked against the problem statement.

| Issue | Result |
|---|---|
| NW-001 gap deadline | Kept on purpose (SPEC.md, A5). The extra second protects events delayed by the network. Late copies arrive at least 4 s after the slot was given up (PS §6.2) and still get `409 STALE_SEQ`. The test `gap-above-deadline` therefore still fails. |
| NW-002 calendar days | Fixed |
| NW-003 sequence number | Fixed |
| NW-004 unsupported device property | Fixed, for any "whether ..." property that the table does not have |
| NW-005 card count per customer | Fixed |

The fixed wordings are also covered by `tests/test_compiler.py`. On Windows, set `PYTHONUTF8=1` before running this suite.
