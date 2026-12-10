# Resolution of the bug report

The reports in this folder describe commit `2f96d2d`. All five issues were reproduced, then checked against the problem statement.

| Issue | Result |
|---|---|
| NW-001 gap deadline | Fixed: a missing event is given up after exactly `gap_timeout_ms` |
| NW-002 calendar days | Fixed |
| NW-003 sequence number | Fixed |
| NW-004 unsupported device property | Fixed, for any "whether ..." property that the table does not have |
| NW-005 card count per customer | Fixed |

The fixed wordings are also covered by `tests/test_compiler.py`. On Windows, set `PYTHONUTF8=1` before running this suite.
