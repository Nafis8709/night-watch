"""Seeded challenge nights whose edge conditions cannot disappear by chance."""

from random import Random

from qa.generators.feature_cases import PHRASES
from qa.generators.rules import leaf, rule, ruleset, wire
from qa.generators.scenario import Scenario, envelope, error, event, internal, ts, verdict


def card_boundary(seed):
    rng = Random(seed)
    amount = rng.choice((101, 250, 4294967297))
    threshold = leaf("event.amount", "gte", amount)
    small_cards = leaf("f.small_card_10m", "gte", 1) | {"phrase": PHRASES["small_card_10m"]}
    ast = {"all": [threshold, small_cards]}
    policy = ruleset(rule(ast, decision="HOLD", reason="CARD_TESTING", outcome_first=bool(seed % 2)))
    s = Scenario(f"card-boundary-{seed}", balances=(amount * 3 + 400, 1000))
    s.add(event(2, "CARD_TXN", 99, amount=99, received_at=ts(805)))
    s.add(event(3, "CARD_TXN", 100, amount=100, received_at=ts(800)))
    s.add(event(4, "CARD_TXN", 101, amount=101))
    s.add(event(5, "CARD_TXN", 102, amount=100, card_id="Card-other"))
    s.update(6, policy, 699)
    s.add(event(7, "CARD_TXN", 700, amount=amount))
    s.add(event(8, "CARD_TXN", 701, amount=amount))
    return s.end(9, 702)


def mixed_pressure(seed):
    rng = Random(seed)
    captured, overflow, released = (rng.randint(100, 300) for _ in range(3))
    cash = captured + overflow + released
    s = Scenario(f"mixed-pressure-{seed}", ruleset(default="HOLD"), balances=(cash, 0, 0), capacity=1)

    held = s.item(internal(2, amount=captured, seconds=3590, received_at=ts(3690)))
    premature = s.item(event(3, "BILL_PAY", 3591, n=2, amount=1))
    capped = s.item(internal(4, amount=overflow, seconds=3592))
    capture = s.item(verdict(5, 2, "LEGIT", 3593))
    drain = s.item(event(6, "BILL_PAY", 3594, n=2, amount=captured + overflow))

    # A new clock hour permits another hold. Its subsequent release must restore funds while frozen.
    second = s.item(internal(7, amount=released, destination=3, seconds=3600))
    credit = s.item(event(8, "REMITTANCE_IN", 3601, amount=11))
    freeze = ruleset(rule(leaf("event.amount", "gte", 1), decision="DECLINE", reason="ACCOUNT_TAKEOVER", freeze=True))
    update = s.item(envelope(9, "RULES_UPDATE", 3602, rules=wire(freeze)), freeze)
    frozen = s.item(event(10, "TRANSFER", 3603, amount=11))
    release = s.item(verdict(11, 7, "FRAUD", 3604))
    blocked = s.item(event(12, "TRANSFER", 3605, amount=released + 11))
    # Reverse arrival remains within the judge's out-of-order wave stagger.
    prefix = [held, premature, capped, capture, drain, second, credit, update, frozen, release, blocked]
    s.batches.append([row | {"delay": index * 0.006} for index, row in enumerate(reversed(prefix))])
    s.batches.append([held, frozen, release, error(frozen["event"] | {"amount": 10}, "PAYLOAD_MISMATCH", 409)])

    # The declined transfer marked by the analyst still counts toward history and confirms its payee.
    s.add(verdict(13, 10, "FRAUD", 3606))
    s.add(event(14, "SALARY_CREDIT", 3607, n=2, amount=100))
    fraud = leaf("counterparty.confirmed_fraud", "eq", True)
    hist = leaf("f.out_count_10m", "gte", 1) | {"phrase": PHRASES["out_count_10m"]}
    policy = ruleset(rule(fraud, id="F", priority=0), rule(hist, id="L", priority=1))
    s.update(15, policy, 3608)
    probe = event(16, "TRANSFER", 3609, n=2, amount=100)
    s.batches.append([error(probe | {"amount": 0}, "INVALID_FIELD")])
    s.add(probe)
    s.add(event(17, "BILL_PAY", 3610, n=2, amount=1))
    s.add(event(18, "BILL_PAY", 3611, amount=released + 12))
    return s.end(19, 3612)


def grouped_payee(seed):
    rng = Random(seed)
    level = rng.choice((10, 150, 4294967297))
    memo = rng.choice(("দ্রুত", "gift", "café"))
    ast = {
        "all": [
            leaf("event.amount", "gte", level),
            {"any": [leaf("event.memo", "contains_any", [memo]), leaf("counterparty.is_new", "eq", True)]},
        ]
    }
    statement = (
        f"If both the amount is {level} Taka or more and either the memo contains any of these, ignoring case: "
        f'"{memo}" or whether the payee is new is equal to true, then hold it for the analysts as a social '
        "engineering scam, and don't check any further rules."
    )
    s = Scenario(
        f"grouped-payee-{seed}", ruleset(rule(ast, reason="SOCIAL_ENGINEERING_SCAM", text=statement)), balances=(level * 8, 1000), capacity=10
    )
    established = {"account_id": "X-old", "bank": "Bank", "name": "Same displayed name", "first_seen": "2026-12-09"}
    new = established | {"account_id": "X-new", "first_seen": None}
    for seq, (amount, value, target) in enumerate(
        (
            (level - 1, memo, new | {"account_id": "X-decoy"}),
            (level, None, new),
            (level, None, established),
            (level, memo.upper(), established),
            (level + 1, "unrelated", established),
        ),
        2,
    ):
        s.add(event(seq, "TRANSFER", amount=amount, memo=value, counterparty=target))
    return s.end(7)


def undefined_history(seed):
    rng = Random(seed)
    variant = seed % 4
    cases = (
        ("merchant-card-count", "CARD_TXN", "the number of earlier card payments at the same merchant in the 10 minutes before this event"),
        (
            "inclusive-bill-count",
            "BILL_PAY",
            "the number of bill payments from the same account in the 20 minutes before this event, including this event",
        ),
        ("merchant-card-max", "CARD_TXN", "the largest amount among earlier card payments to the same merchant in the 30 minutes before this event"),
        ("unlisted-window", "CARD_TXN", "the number of earlier card payments on the same card in the 11 minutes before this event"),
    )
    label, kind, phrase = cases[variant]
    ast = leaf("unknown." + label, "is_missing") | {"phrase": phrase}
    s = Scenario(f"undefined-{label}-{seed}", balances=(1000, 1000, 1000))
    s.add(event(2, kind, n=1, amount=rng.randint(1, 100)))
    s.add(event(3, kind, n=2, amount=rng.randint(101, 300)))
    s.update(4, ruleset(rule(ast, decision="DECLINE", reason="CARD_TESTING", outcome_first=bool(seed % 2))))
    s.add(event(5, kind))
    return s.end(6)


def typed_grouped_history(seed):
    level = Random(seed).choice((10, 100, 4294967297))
    outgoing = leaf("f.out_count_10m", "in", ["2", 2]) | {"phrase": PHRASES["out_count_10m"]}
    small = leaf("f.small_card_10m", "gte", 2) | {"phrase": PHRASES["small_card_10m"]}
    ast = {
        "any": [
            {"all": [outgoing, small]},
            {"all": [leaf("event.amount", "gte", level), leaf("event.entry_mode", "eq", "ONLINE")]},
        ]
    }
    sentence = (
        "If either both "
        f'{PHRASES["out_count_10m"]} is one of these: the string "2", 2 and '
        f"{PHRASES['small_card_10m']} is at least 2, or both the amount is at least {level} Taka "
        "and the card entry mode is ONLINE, then decline it as card testing, and don't check any further rules."
    )

    s = Scenario(f"typed-grouped-history-{seed}", balances=(level * 6 + 500, 1000))
    s.add(event(2, "CARD_TXN", amount=100))
    s.add(event(3, "CARD_TXN", amount=99))
    s.update(4, ruleset(rule(ast, decision="DECLINE", reason="CARD_TESTING", text=sentence)))
    s.add(event(5, "CARD_TXN", amount=level))
    s.add(event(6, "CARD_TXN", amount=level, entry_mode="ONLINE"))
    s.add(event(7, "CARD_TXN", amount=level - 1, entry_mode="ONLINE"))
    return s.end(8)
