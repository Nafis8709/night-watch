"""Behaviour of one night: ordering, duplicates, validation, ledger, holds, verdicts and features."""

import time

import pytest

from tests.helpers import card, cashout, customer, envelope, ruleset, send_all, start, transfer, ts, verdict

STOP, GO = "and don't check any further rules.", "and keep checking the rest."
HOLD_BIG = ("R-1", 1, f"If the amount is 10000 Taka or more, hold it as mule activity {GO}")
FREEZE_BIG = ("R-9", 9, f"If the amount is at least 50000 Taka, decline it as an account takeover, freeze the account, {STOP}")
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def run(*batches, **kw):
    """Send batches (or single events) and return [(status, body)] in sending order."""
    return [(s, b) for _, s, b in send_all([b if isinstance(b, (list, int, float)) else [b] for b in batches], **kw)]


def salary(seq, minute, amount, n=1):
    return envelope(seq, "SALARY_CREDIT", minute, customer=customer(n), account_id=f"A-{n}", amount=amount, source="Payroll")


def login(seq, minute, n=1, device="D-1", success=True):
    return envelope(seq, "LOGIN", minute, customer=customer(n), device_id=device, geo="Dhaka", success=success)


def without(event, path):
    *parents, last = path.split(".")
    event = event | {}
    node = event
    for p in parents:
        node[p] = node[p] | {}
        node = node[p]
    del node[last]
    return event


def changed(event, path, value):
    event = without(event, path)
    *parents, last = path.split(".")
    node = event
    for p in parents:
        node = node[p]
    node[last] = value
    return event


# ---- ledger and pipeline -------------------------------------------------------


def test_plain_money():
    out = run(start(), transfer(2, 1, 30000), salary(3, 2, 5000), cashout(4, 3, 75001), cashout(5, 4, 75000), envelope(6, "SESSION_END", 5))
    assert out[0] == (200, ACK) and out[5] == (200, ACK)
    assert [b["balance_after"] for _, b in out[1:5]] == [70000, 75000, 75000, 0]
    assert [b["decision"] for _, b in out[1:5]] == ["APPROVE", "APPROVE", "DECLINE", "APPROVE"]
    assert out[3][1]["reason_codes"] == ["INSUFFICIENT_FUNDS"] and out[3][1]["matched_rules"] == []
    assert all(b["explanation"] for _, b in out[1:5])


def test_internal_transfer_and_hold():
    out = run(
        start(HOLD_BIG),
        transfer(2, 1, 5000, payee="A-2", rail="INTERNAL"),
        cashout(3, 2, 1, n=2),
        transfer(4, 3, 20000, payee="A-2", rail="INTERNAL"),  # held: no credit yet
        cashout(5, 4, 1, n=2),
        verdict(6, 5, 4, "LEGIT"),
        cashout(7, 6, 1, n=2),
        verdict(8, 7, 4, "FRAUD"),  # already resolved: no money effect
        cashout(9, 8, 1, n=1),
        transfer(10, 9, 20000),
        verdict(11, 10, 10, "FRAUD"),
        cashout(12, 11, 1, n=1),
    )
    balances = [b.get("balance_after") for _, b in out]
    assert balances == [None, 95000, 104999, 75000, 104998, None, 124997, None, 74999, 54999, None, 74998]
    assert out[3][1]["decision"] == "HOLD" and out[3][1]["reason_codes"] == ["MULE_ACTIVITY"]


def test_hold_capacity_is_per_clock_hour():
    out = run(
        start(HOLD_BIG, capacity=1),
        transfer(2, 1, 10000),
        verdict(3, 2, 2, "LEGIT"),  # capacity does not come back
        transfer(4, 59, 10000),
        transfer(5, 60, 10000),
    )
    assert [b["decision"] for _, b in out] == ["ACK", "HOLD", "ACK", "APPROVE", "HOLD"]
    assert out[3][1]["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"] and out[3][1]["matched_rules"] == ["R-1"]


def test_freeze():
    out = run(
        start(HOLD_BIG, FREEZE_BIG),
        transfer(2, 1, 50000),
        transfer(3, 2, 10),
        transfer(4, 3, 999999),
        salary(5, 4, 100),
        transfer(6, 5, 10, n=2),
    )
    assert out[1][1]["decision"] == "DECLINE" and out[1][1]["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    assert out[1][1]["matched_rules"] == ["R-1", "R-9"] and out[1][1]["balance_after"] == 100000
    assert out[1][1]["reason_codes"] == ["ACCOUNT_TAKEOVER"]  # the losing HOLD gives no reason
    for _, b in out[2:4]:
        assert (b["decision"], b["reason_codes"], b["actions"], b["matched_rules"]) == ("DECLINE", ["ACCOUNT_FROZEN"], [], [])
    assert out[4][1]["decision"] == "APPROVE" and out[4][1]["balance_after"] == 100100
    assert out[5][1]["decision"] == "APPROVE"


def test_confirmed_fraud_payee():
    rule = ("R-1", 1, f"If the bank's analysts have confirmed this payee as a fraudster, decline it as a social engineering scam {STOP}")
    out = run(start(rule), transfer(2, 1, 10), verdict(3, 2, 2, "FRAUD"), transfer(4, 3, 10, n=2), transfer(5, 4, 10, payee="X-1"), cashout(6, 5, 10))
    assert [b["decision"] for _, b in out] == ["ACK", "APPROVE", "ACK", "DECLINE", "APPROVE", "APPROVE"]
    assert [b.get("facts", {}).get("counterparty.confirmed_fraud") for _, b in out] == [None, False, None, True, False, None]


def test_rule_order_default_and_stop():
    rules = [
        ("b", 5, f"If the amount is at least 1 Taka, approve it with no fraud reason {STOP}"),
        ("a", 5, f"If the amount is at least 100 Taka, hold it as card testing {GO}"),
        ("Z", 6, f"If the amount is at least 1 Taka, decline it as mule activity {GO}"),
    ]
    first = start(*rules)
    first["config"]["rules"]["default"] = {"decision": "HOLD", "reason": "CARD_TESTING"}
    off = ruleset(*rules, decision="DECLINE")
    for r in off["rules"]:
        r["enabled"] = False
    out = run(first, transfer(2, 1, 100), transfer(3, 2, 5), envelope(4, "RULES_UPDATE", 3, rules=off), transfer(5, 4, 5))
    assert out[1][1]["matched_rules"] == ["a", "b"] and out[1][1]["decision"] == "HOLD" and out[1][1]["reason_codes"] == ["CARD_TESTING"]
    assert out[2][1]["matched_rules"] == ["b"] and out[2][1]["reason_codes"] == ["NONE"]
    assert out[3] == (200, ACK)
    assert out[4][1]["decision"] == "DECLINE" and out[4][1]["matched_rules"] == [] and not out[4][1].get("facts")


def test_update_sees_earlier_history_and_all_enabled_facts():
    update = ruleset(
        ("R-1", 1, f"If the amount is at least 1 Taka, approve it with no fraud reason {STOP}"),
        ("R-2", 2, f"If the customer has failed to log in 2 or more times in the 20 minutes before this event, hold it as an account takeover {GO}"),
    )
    out = run(
        start(),
        login(2, 0, success=False),
        login(3, 1, success=False),
        login(4, 2, success=True),
        envelope(5, "RULES_UPDATE", 3, rules=update),
        transfer(6, 20, 10),
        transfer(7, 21, 10),
    )
    assert out[5][1]["facts"] == {"f.failed_logins_20m": 2}  # both ends of the window count
    assert out[6][1]["facts"] == {"f.failed_logins_20m": 1}


def test_duplicate_after_update_repeats_first_answer():
    update = envelope(3, "RULES_UPDATE", 2, rules=ruleset(("R", 1, f"If the amount is at least 1 Taka, decline it as mule activity {STOP}")))
    out = run(start(), transfer(2, 1, 100), update, transfer(2, 1, 100), start(), transfer(4, 3, 100))
    assert out[3] == out[1] and out[4] == out[0]
    assert out[5][1]["decision"] == "DECLINE" and out[5][1]["balance_after"] == 99900


# ---- ordering --------------------------------------------------------------------


def test_out_of_order_wave():
    out = run(start(), [transfer(5, 4, 4), transfer(3, 2, 2), transfer(4, 3, 3), transfer(2, 1, 1)], stagger=0.1)
    assert [b["balance_after"] for _, b in out[1:]] == [99990, 99997, 99994, 99999]


def test_gap_is_given_up_and_late_copy_is_stale():
    began = time.perf_counter()
    out = run(
        start(gap=500),
        [transfer(4, 3, 4), transfer(6, 5, 6), transfer(4, 3, 4)],
        transfer(3, 2, 3),
        transfer(2, 1, 2),
        transfer(7, 6, 7),
        stagger=0.01,
    )
    assert 0.5 < time.perf_counter() - began < 6  # network time included
    assert [b.get("balance_after") for _, b in out] == [None, 99996, 99990, 99996, None, None, 99983]
    assert out[4] == out[5] == (409, {"error": "STALE_SEQ"})


def test_only_winning_rules_give_reasons():
    rules = [
        ("a", 1, f"If the amount is at least 1 Taka, approve it as card testing {GO}"),
        ("b", 2, f"If the amount is at least 10 Taka, hold it as mule activity {GO}"),
        ("c", 3, f"If the amount is at least 10 Taka, hold it as card testing {GO}"),
        ("d", 4, f"If the amount is at least 100 Taka, decline it as a social engineering scam {GO}"),
        ("e", 5, f"If the amount is at least 1000 Taka, decline it with no fraud reason {GO}"),
        ("f", 6, f"If the amount is equal to 7 Taka, hold it with no fraud reason {GO}"),
    ]
    out = run(start(*rules), transfer(2, 1, 1), transfer(3, 2, 10), transfer(4, 3, 100), transfer(5, 4, 1000), transfer(6, 5, 7))
    got = [(b["decision"], b["reason_codes"], b["matched_rules"]) for _, b in out[1:]]
    assert got == [
        ("APPROVE", ["CARD_TESTING"], ["a"]),
        ("HOLD", ["MULE_ACTIVITY", "CARD_TESTING"], ["a", "b", "c"]),
        ("DECLINE", ["SOCIAL_ENGINEERING_SCAM"], ["a", "b", "c", "d"]),
        ("DECLINE", ["SOCIAL_ENGINEERING_SCAM"], ["a", "b", "c", "d", "e"]),
        ("HOLD", ["NONE"], ["a", "f"]),
    ]


def test_duplicate_may_differ_in_received_at():
    first = transfer(3, 2, 100)
    again, waiting = first | {"received_at": ts(30)}, transfer(4, 3, 5)
    opening = start()
    # seq 3 and its copy wait together for seq 2; later copies come after the answer.
    out = send_all([[opening], [first, again, transfer(2, 1, 1)], [again, opening | {"received_at": ts(9)}, waiting], [again | {"amount": 101}]])
    out = [(status, body) for _, status, body in out]
    assert out[1] == out[2] == out[4] and out[1][0] == 200 and out[5] == out[0]
    assert out[6][1]["balance_after"] == 100000 - 106
    assert out[7] == (409, {"error": "PAYLOAD_MISMATCH"})
    bad = send_all([[opening], [first | {"seq": 2}], [first | {"seq": 2, "received_at": "yesterday"}]])
    assert bad[2][1:] == (400, {"error": "INVALID_FIELD"})


def test_payload_mismatch_changes_nothing():
    out = run(start(), transfer(2, 1, 100), transfer(2, 1, 200), transfer(2, 1, 100), transfer(3, 2, 1))
    assert out[2] == (409, {"error": "PAYLOAD_MISMATCH"})
    assert out[3] == out[1] and out[4][1]["balance_after"] == 99899


def test_rush_on_one_account():
    burst = [cashout(n, 1, 10000) for n in range(2, 32)]
    out = run(start(), burst[::-1] + burst, stagger=0)
    bodies = [b for _, b in out[1:]]
    assert sum(b["decision"] == "APPROVE" for b in bodies[:30]) == 10
    assert bodies[:30][::-1] == bodies[30:]
    assert bodies[30]["balance_after"] == 90000 and bodies[-1]["balance_after"] == 0


# ---- validation ------------------------------------------------------------------

MISSING = ["ts", "received_at", "seq", "type", "session_id", "customer", "customer.home_geo", "amount", "rail", "device_id", "geo", "account_id"]
MISSING += ["counterparty", "counterparty.name", "counterparty.first_seen"]


@pytest.mark.parametrize("path", MISSING)
def test_missing_field(path):
    event = transfer(2, 1, 100) | {"session_id_raw": None} if path == "session_id" else without(transfer(2, 1, 100), path)
    out = run(start(), event, transfer(2, 1, 100))
    assert out[1] == (400, {"error": "MISSING_FIELD"})
    assert out[2][1]["balance_after"] == 99900


INVALID = [
    ("amount", 0),
    ("amount", -5),
    ("amount", 10.5),
    ("amount", 10.0),
    ("amount", "10"),
    ("amount", True),
    ("rail", "SWIFT"),
    ("rail", "npsb"),
    ("ts", "2026-12-10 22:01:00"),
    ("ts", "2026-12-10T22:01:00Z"),
    ("ts", "2026-13-10T22:01:00+06:00"),
    ("ts", 5),
    ("received_at", "yesterday"),
    ("seq", 0),
    ("seq", "2"),
    ("seq", 2.0),
    ("customer", []),
    ("customer.segment", "VIP"),
    ("customer.age_band", "60"),
    ("customer.account_age_days", -1),
    ("customer.avg_monthly_out", "1"),
    ("counterparty", "X-9"),
    ("counterparty.first_seen", "05-01-2026"),
    ("counterparty.first_seen", "2026-02-30"),
    ("memo", 5),
    ("geo", 7),
]


@pytest.mark.parametrize(("path", "value"), INVALID)
def test_invalid_field(path, value):
    event = changed(transfer(2, 1, 100) | {"memo": "x"}, path, value)
    out = run(start(), event, transfer(2, 1, 100))
    assert out[1] == (400, {"error": "INVALID_FIELD"})
    assert out[2][1]["balance_after"] == 99900


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b"null", b'"x"', b"{'a':1}", b"\xff\xfe", b'{"a": NaN}'])
def test_malformed(body):
    assert run([body]) == [(400, {"error": "MALFORMED_JSON"})]


def test_unknown_things():
    out = run(
        transfer(2, 1, 5),
        start(),
        transfer(2, 1, 5, n=7),
        transfer(2, 1, 5, payee="A-77", rail="INTERNAL"),
        transfer(2, 1, 5) | {"type": "WIRE"},
        transfer(2, 1, 5, payee="A-77"),
    )
    assert [b.get("error") for _, b in out] == ["UNKNOWN_SESSION", None, "UNKNOWN_ACCOUNT", "UNKNOWN_ACCOUNT", "UNKNOWN_TYPE", None]
    assert [s for s, _ in out] == [400, 200, 400, 400, 400, 200]


def test_optional_memo_unlisted_fields_and_strange_text():
    rule = ("R-1", 1, f'If the memo of the latest earlier transfer from the same account is equal to "Cash", hold it as mule activity {GO}')
    out = run(
        start(rule),
        transfer(2, 1, 5, memo=None, colour=[1]),
        transfer(3, 2, 5, memo="\ud800 লটারি"),
        transfer(4, 3, 5, memo="Cash"),
        transfer(5, 4, 5),
    )
    assert [b.get("facts", {}).get("f.last_memo") for _, b in out[1:]] == [None, None, "\ud800 লটারি", "Cash"]
    assert out[4][1]["decision"] == "HOLD"


def test_uncompilable_ruleset_takes_its_turn():
    bad = envelope(3, "RULES_UPDATE", 2, rules=ruleset(("R", 1, "Lorem ipsum.")))
    out = run(start(HOLD_BIG), transfer(2, 1, 10000), bad, bad, transfer(4, 3, 10000))
    assert out[2] == out[3] == (422, {"error": "COMPILATION_FAILED"})
    assert out[4][1]["decision"] == "HOLD"


# ---- features and facts ------------------------------------------------------------


def test_card_features():
    rule = (
        "R-1",
        1,
        "If any one of these is true: the number of earlier card payments of the same card in the 5 minutes before this event is 9 or more; "
        "the largest amount among the card payments of the same card in the 120 minutes before this event, counting this one too, is more than 99999 Taka; "
        "the largest amount among the earlier card payments of the same card in the 30 minutes before this event is more than 99999 Taka; "
        "or the number of earlier card payments of 100 Taka or less of the same card in the 10 minutes before this event is 9 or more, "
        f"decline it as card testing {GO}",
    )
    names = ("f.card_cnt_5m", "f.card_max_120m", "f.card_max_30m", "f.small_card_10m")
    out = run(start(rule), card(2, 0, 100), card(3, 5, 101), card(4, 11, 7), card(5, 12, 1, n=2, card_id="K-1"), transfer(6, 13, 5))
    assert [tuple(b["facts"][n] for n in names) for _, b in out[1:]] == [
        (0, 100, None, 0),
        (1, 101, 100, 1),
        (0, 101, 101, 0),
        (1, 101, 101, 1),
        (None,) * 4,
    ]


def test_payee_and_built_in_facts():
    rule = (
        "R-1",
        1,
        "If all of these are true: the number of different accounts that sent transfers to the same payee's account in the 60 minutes before this event, "
        "counting this one too, is 2 or more; the customer first paid this payee 10 days ago or more; the hour in Dhaka is less than 6; "
        "the customer last added this payee as a beneficiary 90 minutes ago or less; the event was made in the customer's usual city or district; "
        f"and the amount is at least 10 percent of the customer's average monthly outgoing amount, hold it as mule activity {GO}",
    )
    add = envelope(2, "BENEFICIARY_ADD", 60, customer=customer(2), beneficiary={"account_id": "X-9", "bank": "b", "name": "n"})
    out = run(start(rule), add, transfer(3, 119, 2999), transfer(4, 149, 3000, n=2, first_seen="2026-12-01"))
    assert out[2][1]["facts"] == {
        "f.senders_to_cp_60m": 1,
        "counterparty.first_seen_days": 339,
        "txn.hour": 23,
        "counterparty.mins_since_beneficiary_add": None,
        "txn.geo_is_home": True,
        "txn.amount_pct_of_monthly_avg": 9,
    }
    assert out[3][1]["facts"] == {
        "f.senders_to_cp_60m": 2,
        "counterparty.first_seen_days": 10,  # the Dhaka date has changed by now
        "txn.hour": 0,
        "counterparty.mins_since_beneficiary_add": 89,
        "txn.geo_is_home": True,
        "txn.amount_pct_of_monthly_avg": 10,
    }
    assert out[3][1]["decision"] == "HOLD"


def test_nights_are_isolated():
    a = run(start(FREEZE_BIG), transfer(2, 1, 50000), transfer(3, 2, 1))
    b = run(start(FREEZE_BIG), transfer(2, 1, 1), transfer(3, 2, 1))
    assert a[2][1]["decision"] == "DECLINE" and b[2][1]["balance_after"] == 99998
