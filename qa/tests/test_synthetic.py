import os

import pytest
from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st

from qa.generators.interactions import reserved_internal_trace
from qa.generators.scenario import Scenario, event
from qa.generators.synthetic import generate
from qa.http import dump
from qa.tests.support import ARTIFACTS, assert_case


@pytest.mark.parametrize("seed_value", [7, 18, 42, 99, 7401, *range(120, 135)])
def test_seeded_differential(seed_value):
    case = generate(seed_value)
    dump(ARTIFACTS / "generated" / f"{case['name']}.json", case)
    assert_case(case)


@seed(20261210)
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow], database=None)
@given(balance=st.integers(0, 120), amounts=st.lists(st.integers(1, 60), min_size=1, max_size=8))
def test_available_never_negative(balance, amounts):
    s = Scenario(f"hypothesis-{balance}-{'-'.join(map(str, amounts))}", balances=(balance,))
    for seq, amount in enumerate(amounts, 2):
        s.add(event(seq, "BILL_PAY", amount=amount))
    case = s.end(len(amounts) + 2)
    if os.getenv("QA_SAVE_PROPERTIES"):
        dump(ARTIFACTS / "generated" / f"{case['name']}.json", case)
    assert_case(case)


def test_long_history():
    from qa.generators.rules import leaf, rule, ruleset

    s = Scenario("long-mixed-history", balances=(1000000,) * 3)
    for seq in range(2, 1002):
        kind = ("LOGIN", "CARD_TXN", "BILL_PAY", "TRANSFER")[seq % 4]
        s.add(event(seq, kind, seq, n=seq % 3 + 1, amount=seq))
    ast = leaf("f.out_sum_30m", "gt", 0) | {
        "phrase": (
            "the sum of amounts in earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
            "from the same account in the 30 minutes before this event"
        )
    }
    s.update(1002, ruleset(rule(ast)), 1002)
    s.add(event(1003, "TRANSFER", 1003))
    assert_case(s.end(1004, 1004))


@pytest.mark.parametrize("seed_value", [41, 81, 113])
def test_reserved_internal_trace(seed_value):
    case = reserved_internal_trace(seed_value)
    dump(ARTIFACTS / "generated" / f"{case['name']}.json", case)
    assert_case(case)
