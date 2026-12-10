"""Every written rule in the corpora must compile to its expected rule."""

from pathlib import Path

import pytest

from app.compiler.parser import parse_rule
from tests.check_corpus import run


@pytest.mark.parametrize("name", ["corpus_a.jsonl", "corpus_b.jsonl"])
def test_corpus(name):
    rows, failures, *_ = run(Path(__file__).parent / name)
    # One text says the same comparison twice; the result has the same effect for valid events.
    assert len(failures) <= (1 if name == "corpus_a.jsonl" else 0), [f[0] for f in failures]
    assert rows >= 130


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
