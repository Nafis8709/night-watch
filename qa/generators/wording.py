"""Hand-authored descriptions for contracts that need explicit wording boundaries."""

from qa.generators.rules import leaf, rule, ruleset
from qa.generators.scenario import Scenario, event, ts


def wording_cases():
    nonapplicable = [
        ("event.source", "who paid the salary"),
        ("event.source_country", "the source country of the incoming remittance"),
        ("event.success", "whether this login worked"),
        ("event.old_device_id", "the device before this device change"),
        ("event.new_device_id", "the device after this device change"),
        ("event.method", "the password reset method"),
        ("event.beneficiary.account_id", "the account saved as a payee on this beneficiary add"),
        ("event.beneficiary.bank", "the bank of the payee saved on this beneficiary add"),
        ("event.beneficiary.name", "the name of the payee saved on this beneficiary add"),
        ("event.ref_seq", "the sequence number of the event named in this analyst verdict"),
        ("event.verdict", "this analyst verdict"),
    ]
    for key, spoken in nonapplicable:
        ast = leaf(key, "is_missing") | {"phrase": spoken}
        s = Scenario("absent-" + key, ruleset(rule(ast)))
        s.add(event(2, "TRANSFER"))
        yield s.end(3)

    applicable = [
        ("event.account_id", "the customer's own account at the bank", "A-1", "TRANSFER"),
        ("event.customer.id", "the customer's identifier", "C-1", "TRANSFER"),
        ("event.customer.account_age_days", "the number of days since the customer's account was opened", 500, "TRANSFER"),
        ("event.customer.last_active_days", "the number of days since the customer was last active before tonight", 2, "TRANSFER"),
        ("event.customer.avg_monthly_out", "the customer's average monthly outgoing amount", 2000, "TRANSFER"),
        ("event.customer.home_geo", "the customer's usual city", "Rajshahi", "TRANSFER"),
        ("event.geo", "the city where this transfer was made", "Dhaka", "TRANSFER"),
        ("event.device_id", "the device used", "D-1", "TRANSFER"),
        ("event.counterparty.account_id", "the payee's account", "X-1", "TRANSFER"),
        ("event.agent_id", "the MFS cash-out agent", "Agent-1", "MFS_CASHOUT"),
        ("event.card_id", "the customer's card identifier", "Card-1", "CARD_TXN"),
        ("event.merchant.id", "the merchant's identifier", "M-1", "CARD_TXN"),
        ("event.counterparty.first_seen", "the date the customer first paid this payee", "2026-12-09", "TRANSFER"),
        ("event.type", "the type of this event", "TRANSFER", "TRANSFER"),
    ]
    for key, spoken, value, kind in applicable:
        ast = leaf(key, "eq", value) | {"phrase": spoken}
        if key == "event.type":
            ast["literal"] = "a transfer"
        changes = {}
        if key == "event.counterparty.first_seen":
            changes["counterparty"] = {"account_id": "X-1", "bank": "Bank", "name": "Payee", "first_seen": "2026-12-09"}
        s = Scenario("field-" + key, ruleset(rule(ast)))
        s.add(event(2, kind, **changes))
        yield s.end(3)

    for concept, phrase, kind, count in (
        ("rooted-device", "whether the device is rooted", "TRANSFER", 0),
        ("customer-card-tally", "the number of earlier card payments by the same customer in the 10 minutes before this event", "CARD_TXN", 2),
    ):
        ast = leaf(f"unknown.{concept}", "is_missing") | {"phrase": phrase}
        s = Scenario(concept + "-is-missing", ruleset(rule(ast)))
        for seq in range(2, count + 3):
            s.add(event(seq, kind))
        yield s.end(count + 3)

    ast = {"all": [leaf("event.amount", "in", ["10", 10]), leaf("event.memo", "eq", "approve it")]}
    s = Scenario(
        "typed-list-and-outcome-words-in-memo",
        ruleset(
            rule(
                ast,
                reason="NONE",
                text=(
                    'If both the amount is one of these: the string "10", 10 and the memo is equal to '
                    '"approve it", then hold it with no fraud reason, and do not check any further rules.'
                ).replace("do not check", "don't check"),
            )
        ),
    )
    s.add(event(2, "TRANSFER", memo="approve it"))
    s.add(event(3, "TRANSFER", memo="approve it", amount=11))
    yield s.end(4)

    ast = {"all": [leaf("event.amount", "gte", 10), leaf("event.memo", "eq", "fee"), leaf("event.rail", "eq", "RTGS") | {"literal": "RTGS"}]}
    s = Scenario(
        "spoken-three-conditions",
        ruleset(
            rule(
                ast,
                text=(
                    "Hold it as mule activity when three things come together: the amount is at least 10 Taka, "
                    'the memo is equal to "fee", and the payment is sent by RTGS. Once that matches, '
                    "don't check any further rules."
                ),
            )
        ),
    )
    for seq, rail, memo in ((2, "RTGS", "fee"), (3, "NPSB", "fee"), (4, "RTGS", "other")):
        s.add(event(seq, "TRANSFER", rail=rail, memo=memo))
    yield s.end(5)

    s = Scenario("history-includes-declines-excludes-duplicates", ruleset(default="DECLINE"))
    first = s.add(event(2, "TRANSFER", 10, amount=25))
    s.batches.append([first])
    key = "f.out_sum_30m"
    ast = leaf(key, "eq", 25) | {
        "phrase": (
            "the sum of amounts in earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
            "from the same account in the 30 minutes before this event"
        )
    }
    s.update(3, ruleset(rule(ast)), 130)
    s.add(event(4, "BILL_PAY", 1810, received_at=ts(2000)))
    yield s.end(5, 1811)
