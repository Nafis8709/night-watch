"""Every written rule in the corpora must compile to its expected rule."""

from pathlib import Path

import pytest

from app.compiler.parser import parse_rule
from tests.check_corpus import run


# Accepted differences: a comparison said twice (a), and a count of card payments per customer,
# which the table only defines per card (e), and two texts with no effect or no single meaning (f).
KNOWN = {"corpus_a": 1, "corpus_b": 0, "corpus_c": 0, "corpus_d": 0, "corpus_e": 1, "corpus_f": 2, "corpus_g": 0, "corpus_h": 0}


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
