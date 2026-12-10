import asyncio

import pytest

from qa.generators.deterministic import bank_cases, rules_cases, validation_case
from qa.generators.feature_cases import feature_case
from qa.generators.wording import wording_cases
from qa.night0 import execute
from qa.oracle.features import FEATURES
from qa.tests.support import assert_case


def test_official_night0():
    assert not [row for row in asyncio.run(execute()) if row["differences"]]


@pytest.mark.parametrize("case", [*rules_cases(), *bank_cases(), *wording_cases(), validation_case()], ids=lambda c: c["name"])
def test_contract(case):
    assert_case(case)


@pytest.mark.parametrize("name", list(FEATURES))
def test_history_keywords(name):
    assert_case(feature_case(name))
