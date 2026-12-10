"""Independent checks of the fixture and transport infrastructure."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest

from qa.generators.feature_cases import PHRASES
from qa.generators.interactions import reserved_internal_trace
from qa.generators.scenario import Scenario, envelope, event
from qa.http import OFFICIAL, differences, run_case
from qa.night0 import load
from qa.oracle.features import FEATURES


def test_every_documented_history_feature_has_a_probe():
    assert len(PHRASES) == 49
    assert PHRASES.keys() == FEATURES.keys()


def test_documented_night0_delivery_and_hold():
    path = Path(os.getenv("NIGHT0", str(OFFICIAL)))
    case = load(path)
    assert [[item["event"]["seq"] for item in batch] for batch in case["batches"]] == [[1], [2], [4, 3], [5], [6], [7]]
    transfer = case["batches"][-2][0]["expected"]
    assert (transfer["status"], transfer["body"]["decision"], transfer["body"]["balance_after"]) == (200, "HOLD", 65000)
    assert transfer["body"]["facts"] == {
        "f.mins_since_sim_swap": 15,
        "counterparty.is_new": True,
        "f.out_count_10m": 0,
        "f.failed_logins_45m": 2,
    }


def test_empty_night0_is_not_success(tmp_path):
    file = tmp_path / "empty.json"
    file.write_text(json.dumps({"deliveries": [], "waves": []}))
    with pytest.raises(ValueError, match="no deliveries"):
        load(file)


def test_batch_needs_parallel_progress_and_preserves_partial_failures():
    async def run():
        entered = asyncio.Event()
        s = Scenario("transport-probe")
        first = s.item(event(2, "BILL_PAY"))
        second = s.item(event(3, "BILL_PAY"))
        third = s.item(event(4, "BILL_PAY"))
        s.batches.append([first, second, third])
        expected = {row["event"]["seq"]: row["expected"]["body"] for batch in s.batches for row in batch}

        async def handler(request):
            seq = json.loads(request.content)["seq"]
            if seq == 2:
                await asyncio.wait_for(entered.wait(), timeout=1)
            if seq == 3:
                entered.set()
                raise httpx.ReadTimeout("simulated timeout", request=request)
            body = expected[seq]
            if seq >= 2:
                body = body | {"explanation": "simulated"}
            return httpx.Response(200, json=body)

        async with httpx.AsyncClient(base_url="http://unit.test", transport=httpx.MockTransport(handler)) as api:
            rows = await run_case(api, s.case())
        assert [row["differences"] for row in rows] == [[], [], ["timeout"], []]
        assert rows[2]["actual"]["status"] is None

    asyncio.run(run())


def test_exact_replay_uses_json_types_even_for_ignored_response_fields():
    async def run():
        s = Scenario("duplicate-probe")
        s.batches.append(s.batches[0])
        body = s.batches[0][0]["expected"]["body"]
        actual_fields = iter((True, 1))

        def handler(request):
            return httpx.Response(200, json=body | {"extension": next(actual_fields)})

        async with httpx.AsyncClient(base_url="http://unit.test", transport=httpx.MockTransport(handler)) as api:
            rows = await run_case(api, s.case())
        assert [row["differences"] for row in rows] == [[], ["exact duplicate response"]]

    asyncio.run(run())


def test_missing_facts_shape_and_unknown_names():
    base = {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 28}
    expected = {"status": 200, "body": base | {"facts": {"txn.geo_is_home": None}}}

    def verify(facts):
        return differences(expected, {"status": 200, "body": base | {"facts": facts, "explanation": "approved"}})

    assert verify({"txn.geo_is_home": None, "unknown.metric": None}) == []
    assert verify({}) == ["facts"]
    assert verify({"txn.geo_is_home": None, "event.amount": None}) == ["facts"]


def test_reference_amount_extra_does_not_make_a_non_money_event():
    s = Scenario("ignored-amount")
    row = s.item(event(2, "LOGIN", amount=500))
    assert row["expected"] == {
        "status": 200,
        "body": {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []},
    }
    assert s.item(event(3, "TRANSFER", amount=1000))["expected"]["body"]["balance_after"] == 0
    with pytest.raises(ValueError, match="increasing seq and ts"):
        s.item(envelope(3, "SESSION_END"))


def test_hand_calculated_reserved_internal_trace():
    case = reserved_internal_trace(41)
    rows = {row["event"]["seq"]: row for batch in case["batches"] for row in batch}
    amount = {seq: rows[seq]["event"]["amount"] for seq in (2, 4, 8)}

    def decision(seq):
        body = rows[seq]["expected"]["body"]
        return body["decision"], body["reason_codes"], body["balance_after"]

    assert decision(2) == ("HOLD", ["MULE_ACTIVITY"], amount[4] + amount[8])
    assert decision(3) == ("DECLINE", ["INSUFFICIENT_FUNDS"], 0)
    assert decision(4) == ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], amount[8])
    assert decision(5) == ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], 0)
    assert decision(7) == ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], 0)
    assert decision(8) == ("HOLD", ["MULE_ACTIVITY"], 0)
    assert decision(10) == ("DECLINE", ["INSUFFICIENT_FUNDS"], 0)
    assert decision(12) == ("APPROVE", ["NONE"], 0)
