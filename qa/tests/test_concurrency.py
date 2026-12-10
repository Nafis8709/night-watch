import asyncio

import pytest

from qa.generators.deterministic import schedules
from qa.generators.scenario import Scenario, event
from qa.http import client, run_case
from qa.tests.support import assert_case


@pytest.mark.parametrize("case", list(schedules()), ids=lambda c: c["name"])
def test_delivery(case):
    assert_case(case)


def test_concurrent_isolation():
    async def run():
        cases = []
        for index in range(8):
            s = Scenario(f"isolation-{index}", balances=(index * 10 + 10, 10))
            rows = [s.item(event(seq, "TRANSFER", amount=10)) for seq in range(2, 9)]
            s.batches.append(list(reversed(rows)))
            cases.append(s.end(9))
        async with client() as api:
            results = await asyncio.gather(*(run_case(api, case) for case in cases))
        assert not [row for result in results for row in result if row["differences"]]

    asyncio.run(run())
