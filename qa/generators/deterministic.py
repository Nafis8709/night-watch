"""Small semantic probes and adversarial arrival schedules."""

from copy import deepcopy

from qa.generators.rules import leaf, rule, ruleset, wire
from qa.generators.scenario import Scenario, envelope, error, event, internal, ts, verdict


def rules_cases():
    operators = {
        "eq": (leaf("event.amount", "eq", 10), [9, 10, 11]),
        "neq": (leaf("event.amount", "neq", 10), [9, 10, 11]),
        "gt": (leaf("event.amount", "gt", 10), [9, 10, 11]),
        "gte": (leaf("event.amount", "gte", 10), [9, 10, 11]),
        "lt": (leaf("event.amount", "lt", 10), [9, 10, 11]),
        "lte": (leaf("event.amount", "lte", 10), [9, 10, 11]),
    }
    for label, (ast, amounts) in operators.items():
        s = Scenario(label, ruleset(rule(ast, outcome_first=label in ("gt", "neq"))))
        for seq, amount in enumerate(amounts, 2):
            s.add(event(seq, "TRANSFER", amount=amount))
        yield s.end(5)

    probes = {
        "in-single": (leaf("event.memo", "in", [" Cash "]), [" Cash ", "cash", None]),
        "not-in": (leaf("event.memo", "not_in", ["Cash", "gift"]), ["Cash", "cash", None]),
        "eq-verbatim": (leaf("event.memo", "eq", " Cash "), [" Cash ", " cash ", "Cash"]),
        "neq-missing": (leaf("event.memo", "neq", "Cash"), [None, "", "Cash"]),
        "unicode-contains": (leaf("event.memo", "contains_any", ["É", "টাকা"]), ["CAFE\u0301", "এই টাকা", "unrelated"]),
        "empty-needle": (leaf("event.memo", "contains_any", [""]), [None, "", "cash"]),
        "empty-contains": (leaf("event.memo", "contains_any", []), ["", None, "cash"]),
        "empty-in": (leaf("event.memo", "in", []), ["", None, "cash"]),
        "empty-not-in": (leaf("event.memo", "not_in", []), ["", None, "cash"]),
        "missing": (leaf("event.memo", "is_missing"), ["", None, "__absent__"]),
        "negated-missing-leaf": ({"not": leaf("event.memo", "neq", "Cash")}, [None, "cash", "Cash"]),
        "unsupported-missing": (leaf("unknown.risk", "is_missing"), [""]),
        "unsupported-negated": ({"not": leaf("unknown.risk", "gte", 5)}, [""]),
        "empty-all": ({"all": []}, [""]),
        "empty-any": ({"any": []}, [""]),
        "typed-bool-number": (leaf("counterparty.is_new", "eq", 1) | {"literal": "the number 1"}, [""]),
        "typed-amount-string": (leaf("event.amount", "neq", "10") | {"literal": 'the string "10"'}, [""]),
        "scoped-not": ({"not": {"all": [leaf("event.amount", "eq", 10), leaf("event.memo", "eq", "hi")]}}, ["hi", "bye", None]),
        "nested-all-any": (
            {"all": [leaf("event.amount", "gte", 10), {"any": [leaf("event.memo", "eq", "ok"), leaf("event.memo", "eq", "yes")]}]},
            ["ok", "yes", "no"],
        ),
    }
    for label, (ast, memos) in probes.items():
        s = Scenario(label, ruleset(rule(ast)))
        for seq, memo in enumerate(memos, 2):
            s.add(event(seq, "TRANSFER", **({} if memo == "__absent__" else {"memo": memo})))
        yield s.end(len(memos) + 2)

    for op, spoken in (("gte", "10 Taka or more"), ("lte", "10 Taka or less")):
        ast = leaf("event.amount", op, 10)
        text = f"If the amount is {spoken}, then hold it as mule activity, and don't check any further rules."
        s = Scenario(f"alternative-{op}", ruleset(rule(ast, text=text)))
        for seq, amount in enumerate((9, 10, 11), 2):
            s.add(event(seq, "BILL_PAY", amount=amount))
        yield s.end(5)

    for op, threshold, amount in (("gte", 4294967297, 4294967297), ("gt", -5, 1)):
        s = Scenario(f"integer-{threshold}", ruleset(rule(leaf("event.amount", op, threshold))), balances=(1 << 40, 1000))
        s.add(event(2, "TRANSFER", amount=amount))
        yield s.end(3)

    for fact, op, value, kind in [
        ("event.rail", "eq", "RTGS", "TRANSFER"),
        ("event.customer.segment", "eq", "SALARIED", "TRANSFER"),
        ("event.customer.age_band", "eq", "26-35", "TRANSFER"),
        ("event.entry_mode", "eq", "POS", "CARD_TXN"),
        ("event.merchant.category", "eq", "GROCERY", "CARD_TXN"),
        ("event.merchant.country", "not_in", ["US"], "CARD_TXN"),
        ("event.counterparty.bank", "eq", "Eastern Bank", "TRANSFER"),
        ("event.counterparty.name", "eq", "Payee", "TRANSFER"),
        ("event.biller_category", "eq", "ELECTRICITY", "BILL_PAY"),
    ]:
        ast = leaf(fact, op, value)
        if fact == "event.rail":
            ast["literal"] = "RTGS"
        s = Scenario("field-" + fact, ruleset(rule(ast)))
        s.add(event(2, kind, **({"rail": "RTGS"} if fact == "event.rail" else {})))
        yield s.end(3)

    hit = leaf("event.amount", "gte", 1)
    later_hit = leaf("txn.geo_is_home", "eq", False)
    s = Scenario(
        "priority-stop-disabled",
        ruleset(
            rule(hit, id="Z", priority=1),
            rule(hit, id="b", priority=0, stop=False),
            rule(hit, id="B", priority=0, stop=False),
            rule(hit, id="A", priority=-1, enabled=False),
            rule(leaf("event.amount", "gt", 100), id="0", priority=-1),
            rule(later_hit, id="later", priority=2),
            rule(leaf("counterparty.confirmed_fraud", "is_missing"), id="disabled", enabled=False),
        ),
    )
    s.add(event(2, "TRANSFER"))
    yield s.end(3)

    for decision, reason in (("APPROVE", "NONE"), ("HOLD", "ACCOUNT_TAKEOVER"), ("DECLINE", "DORMANT_REACTIVATION")):
        s = Scenario("default-" + decision, ruleset(default=decision, reason=reason))
        s.add(event(2, "CARD_TXN"))
        yield s.end(3)


def bank_cases():
    ast = leaf("event.amount", "gte", 1)
    hold = ruleset(rule(ast, reason="CARD_TESTING"))
    s = Scenario("holds-freeze-verdicts", hold, balances=(100, 75, 50), capacity=3)
    s.add(internal(2, amount=30))
    s.add(internal(3, amount=50))
    s.add(event(4, "BILL_PAY", amount=20))
    s.add(event(5, "TRANSFER", amount=1))
    s.add(verdict(6, 2, "FRAUD"))
    s.add(event(7, "TRANSFER", amount=30))  # capacity still full
    s.add(verdict(8, 3, "LEGIT"))
    s.add(verdict(9, 3, "LEGIT"))
    s.add(verdict(10, 500, "FRAUD"))
    s.add(event(11, "CARD_TXN", n=2, amount=125))
    s.add(event(12, "REMITTANCE_IN", amount=17))
    s.update(13, ruleset(rule(ast, decision="DECLINE", reason="DORMANT_REACTIVATION", freeze=True)))
    s.add(event(14, "TRANSFER", amount=17))
    s.add(event(15, "SALARY_CREDIT", amount=22))
    s.add(verdict(16, 4, "FRAUD"))
    s.add(event(17, "TRANSFER", amount=59))
    s.add(internal(18, n=3, destination=2, amount=99))
    yield s.end(19)

    s = Scenario("hour-uses-event-time", hold, capacity=1)
    s.add(event(2, "TRANSFER", 3599, received_at=ts(3700)))
    s.add(event(3, "TRANSFER", 3600))
    s.add(verdict(4, 3, "FRAUD", 3601))
    s.add(event(5, "TRANSFER", 3602))
    yield s.end(6, 3603)

    s = Scenario("internal-immediate-and-payee-fraud", balances=(100, 0, 100))
    s.add(internal(2, amount=100))
    s.add(event(3, "BILL_PAY", n=2, amount=100))
    s.add(event(4, "TRANSFER", amount=10))
    s.add(verdict(5, 4, "FRAUD"))
    s.update(6, ruleset(rule(leaf("counterparty.confirmed_fraud", "eq", True), decision="DECLINE", reason="SOCIAL_ENGINEERING_SCAM")))
    s.add(event(7, "TRANSFER", n=3))
    s.add(event(8, "CARD_TXN", n=3))
    yield s.end(9)

    for fact, expected, changes in (
        ("account.balance", 1000, {}),
        ("txn.hour", 22, {"received_at": ts(3660)}),
        ("txn.geo_is_home", True, {"geo": "Rajshahi"}),
        ("txn.amount_pct_of_monthly_avg", 0, {"amount": 19}),
        ("counterparty.is_new", True, {}),
        ("counterparty.first_seen_days", 1, {"counterparty": {"account_id": "X-1", "bank": "Bank", "name": "Payee", "first_seen": "2026-12-09"}}),
        ("counterparty.mins_since_beneficiary_add", 1, {}),
    ):
        s = Scenario("builtin-" + fact, ruleset(rule(leaf(fact, "eq", expected))))
        s.add(event(2, "BENEFICIARY_ADD", 10))
        s.add(event(3, "BENEFICIARY_ADD", 20, n=2))
        s.add(event(4, "TRANSFER", 129, **changes))
        s.add(event(5, "CARD_TXN", 130))
        yield s.end(6, 131)


def compilation_cases():
    ast = leaf("event.amount", "gte", 1)
    hold = ruleset(rule(ast, reason="CARD_TESTING"))
    broken = ruleset(rule(ast, text="Review the paperwork."), default="DECLINE", reason="MULE_ACTIVITY")
    s = Scenario("failed-start-replay", broken, fails=True)
    s.batches.append(s.batches[0])
    s.add(event(2, "TRANSFER"))
    yield s.end(3)

    s = Scenario("failed-update-replay", hold)
    first = s.add(event(2, "TRANSFER"))
    invalid = s.update(3, broken, fails=True)
    s.batches.append([invalid])
    s.add(event(4, "TRANSFER"))
    s.update(5, ruleset())
    s.batches.append([first])
    s.add(event(6, "TRANSFER"))
    yield s.end(7)


def validation_case():
    s = Scenario("validation")
    good = event(2, "TRANSFER")
    for raw in ("{", "[]", "null", '"not an object"'):
        s.batches.append([error(raw, "MALFORMED_JSON")])
    for field, value, result in (
        ("amount", 0, "INVALID_FIELD"),
        ("amount", True, "INVALID_FIELD"),
        ("amount", 10.0, "INVALID_FIELD"),
        ("amount", -1, "INVALID_FIELD"),
        ("amount", None, "MISSING_FIELD"),
        ("seq", 0, "INVALID_FIELD"),
        ("ts", "2026-12-10T22:00:20Z", "INVALID_FIELD"),
        ("rail", "BAD", "INVALID_FIELD"),
        ("type", "NOT_AN_EVENT", "UNKNOWN_TYPE"),
        ("account_id", "A-99", "UNKNOWN_ACCOUNT"),
        ("session_id", "qa-unknown-session", "UNKNOWN_SESSION"),
    ):
        s.batches.append([error(good | {field: value}, result, foreign_session=field == "session_id")])
    for field in ("amount", "received_at", "customer.id", "counterparty.first_seen"):
        invalid = deepcopy(good)
        block = invalid
        if "." in field:
            directory, field = field.split(".")
            block = block[directory]
        del block[field]
        s.batches.append([error(invalid, "MISSING_FIELD")])
    s.batches.append([error(internal(2, destination=99), "UNKNOWN_ACCOUNT")])
    s.add(good | {"extra": ["ignore"], "memo": None})
    return s.end(3)


def schedules():
    s = Scenario("reverse-rush-duplicates-updates", balances=(40, 0, 0), capacity=30)
    rows = [s.item(internal(seq, amount=10)) for seq in range(2, 5)]
    rules = ruleset(rule(leaf("event.amount", "gte", 1)))
    rows.append(s.item(envelope(5, "RULES_UPDATE", rules=wire(rules)), rules))
    rows += [s.item(internal(seq, amount=5)) for seq in range(6, 26)]
    rows.append(s.item(verdict(26, 6, "LEGIT")))
    rows.append(s.item(verdict(27, 7, "FRAUD")))
    rows.append(s.item(event(28, "BILL_PAY", n=2, amount=35)))
    reversed_rows = [row | {"delay": i * 0.002} for i, row in enumerate(reversed(rows))]
    pending = reversed_rows[0]
    s.batches.append(reversed_rows + [pending | {"delay": 0.012}])
    s.batches.append([rows[0], rows[-1], error(pending["event"] | {"amount": 34}, "PAYLOAD_MISMATCH", 409)])
    yield s.end(29)

    s = Scenario("gap-below-deadline")
    earlier, later = [s.item(event(seq, "TRANSFER")) for seq in (2, 3)]
    s.batches.append([later | {"seconds_min": 0.65}, earlier | {"delay": 0.8}])
    yield s.end(4)

    s = Scenario("two-gaps-and-judge-late")
    row3 = s.item(event(3, "TRANSFER"))
    row5 = s.item(event(5, "TRANSFER"))
    s.batches.append([row5 | {"seconds_min": 1.35}, row3 | {"seconds_min": 1.35, "delay": 0.02}])
    s.batches.append([error(event(seq, "TRANSFER"), "STALE_SEQ", 409, delay=4.1) for seq in (2, 4)])
    s.batches.append([row3, row5])
    yield s.end(6)

    s = Scenario("gap-above-deadline")
    row = s.item(event(3, "TRANSFER"))
    s.batches.append([row | {"seconds_min": 1.35, "seconds_max": 1.85}, error(event(2, "TRANSFER"), "STALE_SEQ", 409, delay=2.0)])
    yield s.end(4)
