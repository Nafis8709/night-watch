import asyncio
import os

import pytest

from qa.generators.deterministic import bank_cases, compilation_cases, rules_cases, validation_case
from qa.generators.feature_cases import PHRASES, feature_case
from qa.generators.interactions import interaction_cases
from qa.generators.wording import wording_cases
from qa.night0 import execute
from qa.tests.support import assert_case


def test_official_night0():
    assert not [row for row in asyncio.run(execute()) if row["differences"]]


@pytest.mark.parametrize("case", [*rules_cases(), *bank_cases(), *wording_cases(), *interaction_cases(), validation_case()], ids=lambda c: c["name"])
def test_contract(case):
    assert_case(case)


@pytest.mark.parametrize("name", list(PHRASES))
def test_history_keywords(name):
    assert_case(feature_case(name))


@pytest.mark.skipif(os.getenv("QA_TEST_COMPILATION_FAILURE") != "1", reason="invalid English is outside the judge guarantee")
@pytest.mark.parametrize("case", list(compilation_cases()), ids=lambda c: c["name"])
def test_exploratory_compilation_fallback(case):
    assert_case(case)
