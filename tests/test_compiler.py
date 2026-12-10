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
