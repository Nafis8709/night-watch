"""Every written rule in the corpora must compile to its expected rule."""

import json
from pathlib import Path

import pytest

from app.compiler.parser import parse_rule
from tests.check_corpus import run

# Accepted differences: a comparison said twice (a) and a text without a single meaning (f).
KNOWN = {"corpus_a": 1, "corpus_b": 0, "corpus_c": 0, "corpus_d": 0, "corpus_e": 0, "corpus_f": 1, "corpus_g": 0, "corpus_h": 0}


@pytest.mark.parametrize("name", KNOWN)
def test_corpus(name):
    rows, failures, *_ = run(Path(__file__).parent / f"{name}.jsonl")
    assert rows > 40
    assert len(failures) <= KNOWN[name], [f[0] for f in failures]


@pytest.mark.parametrize("text", ["Cox’s", "Cash — now", "a–b", "“x”", " বিকাশ ", "rent, or 5 and (b)"])
def test_quoted_text_is_kept_exactly(text):
    rule, _ = parse_rule(f'If the memo contains any of these, ignoring case: "{text}", hold it as mule activity, and keep checking the rest.')
    assert rule["when"] == {"fact": "event.memo", "op": "contains_any", "value": [text]}


@pytest.mark.parametrize(("minutes", "fact"), [(30, "f.dev_fail_30m"), (45, "UNDEFINED"), (60, "UNDEFINED")])
def test_device_count_is_not_a_customer_count(minutes, fact):
    rule, _ = parse_rule(
        f"If the number of failed logins from the same device in the {minutes} minutes before this event is at least 3, "
        "hold it as an account takeover, and keep checking the rest."
    )
    assert rule["when"] == {"fact": fact, "op": "gte", "value": 3}


def test_unknown_condition_never_matches_and_keeps_the_ruleset():
    rule, doubts = parse_rule("If the moon is full tonight, hold it as mule activity, and keep checking the rest.")
    assert rule["when"]["fact"] == "UNDEFINED" and rule["then"]["decision"] == "HOLD" and doubts


@pytest.mark.parametrize(
    ("condition", "fact"),
    [
        ("the number of calendar days since the customer first paid this payee is equal to 1", "counterparty.first_seen_days"),
        ("the customer first paid this payee 3 calendar days ago or less", "counterparty.first_seen_days"),
        ("the sequence number of the event named in this analyst verdict is missing or null", "event.ref_seq"),
        ("whether the device is rooted is missing or null", "UNDEFINED"),
        ("whether the payee is confirmed as a fraudster is missing or null", "counterparty.confirmed_fraud"),
        ("the number of earlier card payments by the same customer in the 10 minutes before this event is missing or null", "UNDEFINED"),
        ("the customer's card has had 3 or more card payments in the 10 minutes before this event", "f.card_count_10m"),
    ],
)
def test_wordings_from_the_independent_qa(condition, fact):
    rule, _ = parse_rule(f"If {condition}, hold it as mule activity, and keep checking the rest.")
    assert rule["when"]["fact"] == fact


# A description that differs from every keyword in scope, filter or inclusion of the current event is a missing fact.
HISTORY = [
    ("the number of earlier card payments at the same merchant in the 10 minutes before this event is 3 or more", "UNDEFINED"),
    ("3 or more earlier card payments were made at this merchant in the 10 minutes before this event", "UNDEFINED"),
    ("the largest earlier card payment at the same merchant in the 30 minutes before this event is 500 Taka or more", "UNDEFINED"),
    ("the number of earlier bill payments from the same account in the 20 minutes before this event, this event included, is 2 or more", "UNDEFINED"),
    ("the number of earlier bill payments from the same account in the 20 minutes before this event is 2 or more", "f.bills_20m"),
    (
        "the number of earlier bill payments from the same account in the 20 minutes before this event, not counting this event, is 2 or more",
        "f.bills_20m",
    ),
    ("the largest earlier transfer to the same payee in the 60 minutes before this event is 500 Taka or more", "UNDEFINED"),
    ("the largest earlier transfer from the same account in the 60 minutes before this event is 500 Taka or more", "f.tr_max_60m"),
    ("the number of earlier MFS cash-outs with the same agent in the 10 minutes before this event is 2 or more", "UNDEFINED"),
    ("the number of earlier MFS cash-outs from the same account in the 10 minutes before this event is 2 or more", "f.cashouts_10m"),
    ("the number of earlier online card payments on the same card in the 10 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of earlier RTGS transfers from the same account in the 10 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of earlier declined card payments on the same card in the 10 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of earlier card payments on the same card in the 10 minutes before this event, including this one, is 3 or more", "UNDEFINED"),
    ("the number of earlier failed logins by the same customer from the same city in the 30 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of successful logins by the same customer in the 30 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of different merchants paid with the same card in the 30 minutes before this event is 3 or more", "UNDEFINED"),
    (
        "the number of different agents used by the same account for MFS cash-outs in the 90 minutes before this event, counting this event, is 3 or more",
        "f.agents_90m",
    ),
    (
        "the number of different agents used by the same account for MFS cash-outs in the 90 minutes before this event, not counting this event, is 3 or more",
        "UNDEFINED",
    ),
    (
        "the number of different accounts that sent transfers to the same payee in the 30 minutes before this event, this one included, is 3 or more",
        "f.cp_senders_30m",
    ),
    (
        "the number of different accounts that sent transfers to the same payee in the 30 minutes before this event, not counting this one, is 3 or more",
        "UNDEFINED",
    ),
    ("the number of earlier transfers to the same payee in the 60 minutes before this event is 3 or more", "UNDEFINED"),
    (
        "the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this event, this one included, is 3000 Taka or more",
        "UNDEFINED",
    ),
    (
        "the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this event, this one included, is 3000 Taka or more",
        "f.out_sum_30m_inc",
    ),
    ("the sum of earlier card payments on the same card in the 30 minutes before this event is 3000 Taka or more", "UNDEFINED"),
    ("the number of earlier card payments of 500 Taka or less on the same card in the 10 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of earlier card payments of 100 Taka or less on the same card in the 10 minutes before this event is 3 or more", "f.small_card_10m"),
    ("the number of earlier card payments of 100 Taka or less at the same merchant in the 10 minutes before this event is 3 or more", "UNDEFINED"),
    ("the number of password resets for the same customer in the 60 minutes before this event is 2 or more", "UNDEFINED"),
    (
        "the largest earlier card payment on the same card in the 120 minutes before this event, this one included, is 900 Taka or more",
        "f.card_max_120m",
    ),
    (
        "the largest earlier card payment on the same card in the 120 minutes before this event, not counting this one, is 900 Taka or more",
        "UNDEFINED",
    ),
    ("the number of different devices the same customer logged in from in the 60 minutes before this event is 3 or more", "f.devices_60m"),
    (
        "the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this event, this event included, is 3 or more",
        "UNDEFINED",
    ),
    (
        "the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same device in the 10 minutes before this event is 3 or more",
        "UNDEFINED",
    ),
]


@pytest.mark.parametrize(("condition", "fact"), HISTORY)
def test_history_is_exactly_one_keyword_or_missing(condition, fact):
    rule, _ = parse_rule(f"If {condition}, hold it as mule activity, and keep checking the rest.")
    found = json.dumps(rule["when"])
    assert fact in found and (fact != "UNDEFINED" or '"f.' not in found)


# Everyday sentences of the kind a risk officer would say, with the comparisons they mean.
SPOKEN = [
    ("this card has already been used for 4 or more card payments in the 5 minutes before this one", [("f.card_cnt_5m", "gte", 4)]),
    (
        "the same card was charged 3 or more times in the 10 minutes before this one and this charge is at least 5000 Taka",
        [("f.card_count_10m", "gte", 3), ("event.amount", "gte", 5000)],
    ),
    (
        "the same card already made 3 or more payments of 100 Taka or less in the 10 minutes before this event, and this one is online",
        [("f.small_card_10m", "gte", 3), ("event.entry_mode", "eq", "ONLINE")],
    ),
    (
        "at least 3 different accounts, this one included, sent money to this payee by transfer in the 30 minutes before this event",
        [("f.cp_senders_30m", "gte", 3)],
    ),
    (
        "4 or more different accounts have transferred money to this payee in the 60 minutes before this event, counting this transfer",
        [("f.senders_to_cp_60m", "gte", 4)],
    ),
    (
        "4 or more different accounts had already transferred money to this payee in the 60 minutes before this event, not counting this transfer",
        [("f.payers_60m", "gte", 4)],
    ),
    (
        "this payee has received transfers from 3 or more different accounts in the 15 minutes before this event, including this one",
        [("f.senders_15m", "gte", 3)],
    ),
    ("the customer has withdrawn cash through MFS 2 or more times in the 60 minutes before this event", [("f.cash_count_60m", "gte", 2)]),
    (
        "this account has made 2 or more MFS cash-outs in the 10 minutes before this event and this is another MFS cash-out",
        [("f.cashouts_10m", "gte", 2)],
    ),
    (
        "the account has used 3 or more different agents for MFS cash-outs in the 90 minutes before this event, counting this one",
        [("f.agents_90m", "gte", 3)],
    ),
    ("the customer logged in from 3 or more different devices in the 60 minutes before this event", [("f.devices_60m", "gte", 3)]),
    (
        "3 or more different customers have logged in or sent transfers from this device in the 60 minutes before this event",
        [("f.dev_people_60m", "gte", 3)],
    ),
    ("there were 4 or more failed logins on this device in the 30 minutes before this event", [("f.dev_fail_30m", "gte", 4)]),
    (
        "this device was used for 2 or more transfers or MFS cash-outs of at least 10000 Taka in the 60 minutes before this event",
        [("f.dev_big_60m", "gte", 2)],
    ),
    (
        'the customer\'s password was reset 45 minutes ago or less by "CALL_CENTER"',
        [("f.mins_since_reset", "lte", 45), ("f.last_reset_method", "eq", "CALL_CENTER")],
    ),
    ("the customer's last successful login was more than 120 minutes ago", [("f.mins_since_login", "gt", 120)]),
    ("the customer last failed to log in 10 minutes ago or less", [("f.mins_since_fail", "lte", 10)]),
    (
        "the customer switched to a new device 30 minutes ago or less and the payment is at least 80 percent of their average monthly outgoing amount",
        [("f.mins_since_device_change", "lte", 30), ("txn.amount_pct_of_monthly_avg", "gte", 80)],
    ),
    ("the payee was saved as a beneficiary by this customer less than 15 minutes ago", [("counterparty.mins_since_beneficiary_add", "lt", 15)]),
    (
        'the customer is elderly, the payee is new to them, and the memo contains any of these, ignoring case: "lottery", "prize"',
        [("event.customer.segment", "eq", "ELDERLY"), ("counterparty.is_new", "eq", True), ("event.memo", "contains_any", ["lottery", "prize"])],
    ),
    (
        "the customer has not been active for 180 days or more before tonight and the amount is more than 20000 Taka",
        [("event.customer.last_active_days", "gte", 180), ("event.amount", "gt", 20000)],
    ),
    ("the customer was last active 365 or more days before tonight", [("event.customer.last_active_days", "gte", 365)]),
    (
        "this account has sent a total of 100000 Taka or more in outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this event",
        [("f.out_sum_60m", "gte", 100000)],
    ),
    (
        "the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this event, this one included, add up to 90000 Taka or more",
        [("f.out_sum_30m_inc", "gte", 90000)],
    ),
    (
        "the account sent out no outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this event",
        [("f.out_cnt_60m", "eq", 0)],
    ),
    (
        "the account has sent at least 50000 Taka to payees it had never paid before, by transfer, in the 90 minutes before this event",
        [("f.out_new_sum_90m", "gte", 50000)],
    ),
    ("the biggest transfer this account sent in the 60 minutes before this event was 40000 Taka or more", [("f.tr_max_60m", "gte", 40000)]),
    ("the payment happened outside the customer's usual city or district", [("txn.geo_is_home", "eq", False)]),
    ("the transfer was made from the customer's usual city or district", [("txn.geo_is_home", "eq", True)]),
    (
        'it is an online card payment at a merchant outside Bangladesh, meaning the merchant\'s country is something other than "BD"',
        [("event.entry_mode", "eq", "ONLINE"), ("event.merchant.country", "neq", "BD")],
    ),
    ("the hour on the clock in Dhaka is less than 5", [("txn.hour", "lt", 5)]),
    ("the customer's remaining balance just before this payment is less than 1000 Taka", [("account.balance", "lt", 1000)]),
    ("the bank's analysts have already confirmed this payee as a fraudster", [("counterparty.confirmed_fraud", "eq", True)]),
    ("the customer first paid this payee 2 days ago or less", [("counterparty.first_seen_days", "lte", 2)]),
    (
        "the customer is aged 60 or more and this is a transfer of 30000 Taka or more to a payee they have never paid before",
        [("event.customer.age_band", "eq", "60+"), ("event.amount", "gte", 30000), ("counterparty.is_new", "eq", True)],
    ),
    ("the account is less than 30 days old", [("event.customer.account_age_days", "lt", 30)]),
    (
        'the biller category is equal to "ELECTRICITY" and the account already paid 2 or more bills in the 20 minutes before this event',
        [("event.biller_category", "eq", "ELECTRICITY"), ("f.bills_20m", "gte", 2)],
    ),
    ('the last transfer from this account had the memo "test"', [("f.last_memo", "eq", "test")]),
    (
        "it's an internal transfer and the receiving account got transfers from 2 or more different accounts in the 60 minutes before this event, with this one counted",
        [("event.rail", "eq", "INTERNAL"), ("f.senders_to_cp_60m", "gte", 2)],
    ),
    ("the customer's risk score is more than 80", [("UNDEFINED", "gt", 80)]),
    (
        "the largest card payment on this card in the 120 minutes before this event, counting this one, is 10000 Taka or more",
        [("f.card_max_120m", "gte", 10000)],
    ),
    ("this card's biggest earlier payment in the 30 minutes before this event was less than 100 Taka", [("f.card_max_30m", "lt", 100)]),
    (
        "the same customer's earlier transfers and logins in the 60 minutes before this event total 5000 Taka or more",
        [("f.cust_amt_60m", "gte", 5000)],
    ),
]


def comparisons(cond):
    if "fact" in cond:
        return [(cond["fact"], cond["op"], cond.get("value"))]
    return [c for child in cond.get("all", cond.get("any", [])) for c in comparisons(child)]


@pytest.mark.parametrize(("condition", "expected"), SPOKEN)
def test_everyday_sentences(condition, expected):
    for text in (
        f"If {condition}, hold it as mule activity, and keep checking the rest.",
        f"Hold it as mule activity when {condition}. Keep checking the rest.",
    ):
        rule, _ = parse_rule(text)
        found = [c for c in comparisons(rule["when"]) if c[0] != "event.type"]
        assert sorted(map(str, found)) == sorted(map(str, expected))
