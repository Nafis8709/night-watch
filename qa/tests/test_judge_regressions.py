import json

import pytest

from qa.http import ROOT
from qa.tests.support import assert_case


@pytest.mark.parametrize("name", ["merchant-card-count", "merchant-card-max", "inclusive-bill-count"])
def test_undefined_history_is_missing(name):
    path = ROOT / "cases" / "adversarial" / f"{name}.json"
    assert_case(json.loads(path.read_text()))
