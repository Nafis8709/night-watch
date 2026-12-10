"""Targeted interactions whose prerequisites are guaranteed by construction."""

from random import Random

from qa.generators.rules import leaf, rule, ruleset
from qa.generators.scenario import Scenario, event, internal, ts, verdict


def reserved_internal_trace(seed):
    # Both verdicts target open holds. The seeded amounts vary without invalidating the setup.
    rng = Random(seed)
    captured, overflow, released = (rng.randint(7, 31) for _ in range(3))
    start = captured + overflow + released
    hold = ruleset(rule(leaf("event.amount", "gt", 0)))
    s = Scenario(f"reserved-internal-trace-{seed}", hold, balances=(start, 0, 0), capacity=1)
    held = s.add(internal(2, amount=captured))
    s.add(event(3, "BILL_PAY", n=2, amount=1))
    s.add(internal(4, amount=overflow))
    s.add(event(5, "BILL_PAY", n=2, amount=overflow))
    s.add(verdict(6, 2, "LEGIT"))
    s.add(event(7, "BILL_PAY", n=2, amount=captured))
    s.batches.append([held])
    s.add(internal(8, amount=released, destination=3, seconds=3600))
    s.add(verdict(9, 8, "FRAUD", 3601))
    s.add(event(10, "BILL_PAY", 3602, n=3, amount=1))
    s.update(11, ruleset(), 3603)
    s.add(event(12, "BILL_PAY", 3604, amount=released))
    return s.end(13, 3605)


def interaction_cases():
    age = leaf("counterparty.mins_since_beneficiary_add", "eq", 1)
    s = Scenario("beneficiary-scopes", ruleset(rule(age)))
    s.add(event(2, "BENEFICIARY_ADD", 10))
    s.add(event(3, "BENEFICIARY_ADD", 100, n=2))
    other = {"account_id": "X-2", "bank": "Bank", "name": "Different payee"}
    s.add(event(4, "BENEFICIARY_ADD", 110, beneficiary=other))
    s.add(event(5, "TRANSFER", 129, received_at=ts(200)))
    s.add(event(6, "TRANSFER", 130))
    yield s.end(7, 131)

    fraud = leaf("counterparty.confirmed_fraud", "eq", True)
    s = Scenario("declined-payee-fraud", ruleset(default="DECLINE"))
    s.add(event(2, "TRANSFER"))
    s.add(verdict(3, 2, "FRAUD"))
    s.update(4, ruleset(rule(fraud, decision="DECLINE", reason="SOCIAL_ENGINEERING_SCAM")))
    s.add(event(5, "TRANSFER", n=2))
    s.add(event(6, "TRANSFER", n=2, counterparty=other | {"first_seen": None}))
    yield s.end(7)

    condition = {
        "not": {
            "all": [
                leaf("event.amount", "gte", 10),
                {
                    "any": [
                        leaf("event.memo", "eq", "gift"),
                        {
                            "all": [
                                leaf("event.rail", "eq", "RTGS") | {"literal": "RTGS"},
                                leaf("event.amount", "lte", 20),
                            ]
                        },
                    ]
                },
            ]
        }
    }
    s = Scenario("nested-five-levels", ruleset(rule(condition)))
    for seq, (amount, memo, rail) in enumerate(
        [
            (10, "gift", "NPSB"),
            (15, "fee", "RTGS"),
            (21, "fee", "RTGS"),
            (5, "gift", "RTGS"),
            (15, "fee", "NPSB"),
        ],
        2,
    ):
        s.add(event(seq, "TRANSFER", amount=amount, memo=memo, rail=rail))
    yield s.end(7)

    # Null can be a literal as well as a missing fact. Only is_missing is true on missing.
    for op, spoken in (("eq", "is equal to null"), ("neq", "is something other than null")):
        missing = leaf("event.memo", op, None)
        sentence = f"If the memo {spoken}, then hold it as mule activity, and don't check any further rules."
        s = Scenario(f"null-literal-{op}", ruleset(rule(missing, text=sentence)))
        for seq, memo in enumerate((None, "", "fee"), 2):
            s.add(event(seq, "TRANSFER", memo=memo))
        yield s.end(5)

    # An ignored extra is a decoy for a real fact that does not apply to this event.
    s = Scenario("ignored-inputs-are-not-facts", ruleset(rule(leaf("txn.geo_is_home", "is_missing"))))
    s.add(event(2, "CARD_TXN", geo="Rajshahi"))
    s.add(event(3, "LOGIN", amount=500))
    yield s.end(4)
