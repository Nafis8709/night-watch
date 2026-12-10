# Night Watch bug report

Target commit `2f96d2dd5fd4fce61a28e192d1b29484f0cf2a51`. Each issue was reproduced against the public HTTP API on localhost, then traced to the implementation. Set `BASE_URL` to the local server and run the commands from the repository root. All four rule failures reduce to a start with one rule, one payment, and session end. Their rule is `R`, with APPROVE/NONE as the default. The fixture holds the complete request and expected response.

## NW-001 — HIGH — The sequence-gap deadline is one second too long

- **Specification** — PS §§6.2, 7.7, 8.4. Give up a missing slot after its configured 1500 ms wait, then reject it as stale.
- **Minimal input** — Start with 1000 Taka, send seq 3 for 10 Taka, send the missing seq 2 for 10 Taka 2.0 seconds later, then end.
- **Expected** — Seq 3 returns HTTP 200 APPROVE with 990 before seq 2 arrives. Seq 2 returns HTTP 409 `{"error":"STALE_SEQ"}`.
- **Actual** — Seq 3 completed after about 2.01 s with 980. Seq 2 returned HTTP 200 APPROVE with 990. A standalone replay reproduced both differences.
- **Root cause and fix** — The queue constructor adds `IN_FLIGHT_GRACE = 1.0` to the official configuration. Use the configured duration alone, and decide whether an arrival is timely against the monotonic deadline. Retest both earlier and later arrivals. [Queue deadline](../app/night.py#L12)
- **Confidence** — High in the deadline violation. The 2.0-second send probes the API boundary. Under the judge's specified late-copy schedule, the request comes at least four seconds after the slot is given up, and the matching test passed. [Fixture and observation](failures/observed/gap-above-deadline.json) · [Standalone trace](failures/gap-standalone.txt)

```bash
python -m qa.replay qa/failures/observed/gap-above-deadline.json
```

## NW-002 — CRITICAL — Calendar-day payee age rule is lost during compilation

- **Specification** — RL §§1.4–1.5, 1.7 and §2, `counterparty.first_seen_days`. Compare a whole number of Dhaka calendar days and echo the enabled rule's fact.
- **Minimal input** — The rule holds when “the number of calendar days since the customer first paid this payee is equal to 1.” A transfer on December 10 has `first_seen: "2026-12-09"`.
- **Expected** — HTTP 200 HOLD, `["MULE_ACTIVITY"]`, `matched_rules: ["R"]`, `facts: {"counterparty.first_seen_days":1}`, available balance 990.
- **Actual** — HTTP 200 APPROVE, `["NONE"]`, no matches, `facts: {}`, available balance 990.
- **Root cause and fix** — An early clause check treats “number of calendar days” as an incomplete aggregate. Its exception handles “days” and “minutes” with some modifiers but misses “calendar days.” The recognized subject mapping is never reached. Recognize the calendar-age subject before rejecting incomplete window aggregations. [Clause guard](../app/compiler/phrases.py#L614) · [Payee age mapping](../app/compiler/phrases.py#L385)
- **Confidence** — High. Original and minimized HTTP cases agree, and the parser trace shows the clause becoming an undefined equality. [Minimal fixture and observation](failures/builtin-counterparty.first_seen_days.min.json)

```bash
python -m qa.replay qa/failures/builtin-counterparty.first_seen_days.min.json
```

## NW-003 — CRITICAL — Missing verdict reference condition never matches

- **Specification** — RL §§1.4–1.5 and §2, `event.ref_seq`. The reference field is absent on a transfer, so a missing check is true.
- **Minimal input** — The rule holds when “the sequence number of the event named in this analyst verdict is missing or null.” Deliver a transfer.
- **Expected** — HTTP 200 HOLD, `["MULE_ACTIVITY"]`, match `["R"]`, facts empty, available balance 990.
- **Actual** — HTTP 200 APPROVE, `["NONE"]`, no matches, facts empty, available balance 990.
- **Root cause and fix** — The “number of” guard for incomplete aggregates rejects “sequence number of” before resolving the explicit verdict field. Treat recognized current-event subjects separately from unfinished aggregates. [Clause guard](../app/compiler/phrases.py#L614) · [Verdict field mapping](../app/compiler/phrases.py#L344)
- **Confidence** — High. The HTTP replay reproduces, and tracing shows the same early return as NW-002. [Minimal fixture and observation](failures/absent-event.ref_seq.min.json)

```bash
python -m qa.replay qa/failures/absent-event.ref_seq.min.json
```

## NW-004 — CRITICAL — Unsupported rooted-device fact is treated as a device ID

- **Specification** — RL §§1.4, 1.6 item 5, and §2. Unsupported concepts are missing and match `is_missing`.
- **Minimal input** — A rule holds when the fact “whether the device is rooted” is missing or null. Deliver a transfer with `device_id: "D-1"`.
- **Expected** — HTTP 200 HOLD, `["MULE_ACTIVITY"]`, match `["R"]`, no graded facts, available balance 990.
- **Actual** — HTTP 200 APPROVE, `["NONE"]`, no matches, available balance 990.
- **Root cause and fix** — A generic subject check maps any mention of “device” to `event.device_id`. Require wording that actually identifies the device value. Preserve missing semantics when the phrase describes an unsupported device property. [Device subject fallback](../app/compiler/phrases.py#L442)
- **Confidence** — High. The minimized HTTP response and compiled leaf independently identify the issue. [Minimal fixture and observation](failures/rooted-device-is-missing.min.json)

```bash
python -m qa.replay qa/failures/rooted-device-is-missing.min.json
```

## NW-005 — CRITICAL — A customer-scoped card count becomes a card-scoped count

- **Specification** — RL §§1.4, 1.6 items 3 and 5, and §2. The 10-minute card-payment count uses the same card. A separate count for the same customer is undefined.
- **Minimal input** — A rule holds when “the number of earlier card payments by the same customer in the 10 minutes before this event” is missing or null. Deliver a card payment.
- **Expected** — HTTP 200 HOLD, `["MULE_ACTIVITY"]`, match `["R"]`, no graded facts, available balance 990.
- **Actual** — HTTP 200 APPROVE, `["NONE"]`, no matches, `facts: {"f.card_count_10m":0}`, available balance 990. The original larger case also reports card-scoped counts after earlier payments.
- **Root cause and fix** — The parser identifies `customer.id` as the explicit key. Feature selection accepts its sole per-card candidate and uses most key constraints only to break ties. Treat explicit keys, filters and inclusion requirements as predicates and yield a missing fact when no definition fits. [Feature selection](../app/compiler/phrases.py#L229)
- **Confidence** — High. The compiled condition, reported fact and decision all align with the incorrect key. [Minimal fixture and observation](failures/customer-card-tally-is-missing.min.json) · [Multi-event fixture](failures/observed/customer-card-tally-is-missing.json)

```bash
python -m qa.replay qa/failures/customer-card-tally-is-missing.min.json
```

## Open interpretations and harness corrections

The [independent QA review](QA_REVIEW.md) rechecked all five expectations and reproduced the same five failures against unchanged production. It also records the narrower judge-shaped late-copy schedule.

The PDFs leave mixed matched outcomes, reason aggregation details, and post-end retention open. The implementation's choices in these areas have no confirmed bug entry. The organizer's in-flight late-copy schedule is narrower than the deadline boundary exercised by NW-001. Early collection found duplicate `received_at` keyword arguments in the QA fixture builder. That bug was fixed in QA before HTTP comparisons and never counted against the implementation.
