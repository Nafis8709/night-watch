# Implementation specification

Sources: PS = Night Watch Problem Statement, RL = Night Watch Rule Language. Keyword definitions live in `app/keywords.py` and follow RL §2.

## Endpoints
| Method | Path | Success |
|---|---|---|
| GET | /health | 200 `{"status":"ok"}` |
| POST | /decide | 200 response object, 400/409 `{"error":CODE}` |

## Ordering (PS §6, §8.4)
- O1 Sessions are isolated; events run in `seq` order starting at 1.
- O2 An early event waits for the missing one until `gap_timeout_ms` after the first later event arrived; then the missing seq is given up.
- O3 Same seq, same payload: the first response again, even for waiting events. Different payload: 409 PAYLOAD_MISMATCH.
- O4 A given-up seq that arrives later: 409 STALE_SEQ, no state change.
- O5 A 400 changes no state and does not take the seq's turn.

## Validation (PS §7, §8.4)
Order: JSON object, envelope, known type, session exists, type fields, accounts. Null is MISSING_FIELD, except `memo` and `counterparty.first_seen`. Integers exclude booleans and floats. Timestamps are exactly `YYYY-MM-DDTHH:MM:SS+06:00`. Unlisted fields are ignored.

## Money pipeline (PS §10)
1. SALARY_CREDIT, REMITTANCE_IN: credit, APPROVE, `["NONE"]`.
2. Frozen account: DECLINE `ACCOUNT_FROZEN`.
3. Balance lower than amount: DECLINE `INSUFFICIENT_FUNDS`.
4. Rules (RL §1).
5. HOLD over the hour's capacity (Dhaka clock hour of `ts`): APPROVE, `["HOLD_CAPACITY_EXCEEDED"]`.
6. Final DECLINE with any matched DECLINE rule that freezes: FREEZE action.
7. APPROVE debits, HOLD reserves. INTERNAL credits the receiver on approval, or on a LEGIT verdict.
- Verdicts: FRAUD releases and LEGIT captures an open hold. FRAUD on a processed TRANSFER marks its payee as confirmed fraud.

## Rules (RL §1)
- Order: priority, then id. Disabled rules are skipped. A matched stop rule ends evaluation.
- A leaf on a missing fact or mismatched type is false for every operator except is_missing.
- `facts` holds every feature and built-in fact read by any enabled rule, even one not reached because of a stop.

## Assumptions
- A1 Several matched rules: the strictest decision wins (DECLINE > HOLD > APPROVE). Confirmed by the organisers on 10 December.
- A2 `reason_codes`: reasons only of the matched rules whose decision is the winning one (organisers, 10 December), in evaluation order. Assumed: each reason once, and NONE only when no other reason remains. `matched_rules` keeps every matched rule.
- A3 A duplicate has the same session_id, seq and payload; `received_at` may differ (organisers, 10 December). It is validated but left out of the comparison.
- A4 A `type` that is not a string is INVALID_FIELD; an unknown string is UNKNOWN_TYPE.
- A5 The wait for a missing seq starts when the service receives the first later event and lasts exactly `gap_timeout_ms`.
- A6 A condition with a clear outcome but wording that matches nothing in the keyword table reads a missing fact (RL §1.4), so that rule never matches and the rest of the ruleset stays in force. The log names it. 422 is kept for texts without a recognisable outcome.
- A7 Card payments are counted per card only. A count of card payments per customer or account is not in the table, so it is missing (RL §1.6, item 5). A customer owns one account, so counts of outgoing payments said for the customer use the account keyword.
- A8 A count, sum or maximum whose scope, filter or inclusion of the current event differs from every keyword is missing (RL §1.6, item 5), never the closest keyword.
