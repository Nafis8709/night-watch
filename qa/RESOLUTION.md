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

## Second round (ADVERSARIAL_RUN.md)

The three findings (card payments counted or compared per merchant, and the 20-minute bill count including the current event) were reproduced and fixed. They had one cause: a history description was matched to the closest keyword even when its scope, filter or inclusion of the current event differed. Such a description now reads a missing fact (RL §1.6, item 5). `tests/test_compiler.py` covers 34 wordings of this kind.

## Organizer clarifications (10 December)

- The strictest matched decision wins: DECLINE > HOLD > APPROVE. The service already did this.
- `reason_codes` now lists only reasons of matched rules with the winning decision.
- A duplicate may differ in `received_at`. It now gets the first answer again instead of `409 PAYLOAD_MISMATCH`.

The QA oracle follows the same rules and no longer rejects mixed outcomes.
