import asyncio

import pytest

from qa.generators.deterministic import schedules
from qa.generators.scenario import Scenario, event
from qa.http import client, new_session, post, run_case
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


def test_concurrent_conflict():
    async def run():
        s = Scenario("concurrent-conflict", balances=(90,))
        sid = new_session()
        first = s.batches[0][0]["event"] | {"session_id": sid}
        requests = [event(2, "TRANSFER", amount=n) | {"session_id": sid} for n in (20, 40)]
        async with client() as api:
            assert (await post(api, first))["body"]["decision"] == "ACK"
            replies = await asyncio.gather(*(post(api, e) for e in requests))
            assert sorted(r["status"] for r in replies) == [200, 409]
            winner = next(i for i, reply in enumerate(replies) if reply["status"] == 200)
            assert replies[1 - winner]["body"] == {"error": "PAYLOAD_MISMATCH"}
            available = 90 - requests[winner]["amount"]
            assert replies[winner]["body"]["balance_after"] == available
            replay = await post(api, requests[winner])
            assert (replay["status"], replay["body"]) == (200, replies[winner]["body"])
            follow = await post(api, event(3, "BILL_PAY", amount=available) | {"session_id": sid})
            assert (follow["status"], follow["body"]["decision"], follow["body"]["balance_after"]) == (200, "APPROVE", 0)

    asyncio.run(run())
