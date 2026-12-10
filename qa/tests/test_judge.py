from qa.generators.judge_cases import card_boundary, grouped_payee, mixed_pressure
from qa.judge.__main__ import WAVE_LIMIT, cohorts, generated


def expected(case, seq):
    for batch in case["batches"]:
        for delivery in batch:
            if delivery["event"]["seq"] == seq and delivery["expected"]["status"] == 200:
                return delivery["expected"]["body"]
    raise AssertionError(f"no successful expected response for seq {seq}")


def test_generated_cohorts_keep_full_waves_and_cover_all_families():
    cases = list(generated(42, 30))
    assert cases == list(generated(42, 30))
    assert {c["family"] for c in cases} == {"random", "mixed_pressure", "grouped_payee", "card_boundary", "reserved_internal_trace"}
    packs = list(cohorts(cases))
    assert [case["seed"] for group in packs for case in group] == list(range(42, 72))
    assert all(sum(max(map(len, case["batches"])) for case in group) <= WAVE_LIMIT for group in packs)


def test_card_probes_reach_the_engine_and_distinguish_expiry():
    for seed in range(10):
        case = card_boundary(seed)
        first, after = expected(case, 7), expected(case, 8)
        assert (first["decision"], first["facts"]) == ("HOLD", {"f.small_card_10m": 1})
        assert (after["decision"], after["facts"]) == ("APPROVE", {"f.small_card_10m": 0})


def test_grouped_payee_checks_each_arm_separately():
    case = grouped_payee(42)
    assert [expected(case, seq)["decision"] for seq in range(2, 7)] == ["APPROVE", "HOLD", "APPROVE", "HOLD", "APPROVE"]


def test_mixed_pressure_witnesses_for_financial_state():
    case = mixed_pressure(42)
    assert [d["event"]["seq"] for d in case["batches"][1]] == list(range(12, 1, -1))
    assert expected(case, 3)["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert expected(case, 4)["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert expected(case, 6)["balance_after"] == 0
    assert expected(case, 7)["decision"] == "HOLD"
    assert expected(case, 10)["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    assert expected(case, 12)["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert expected(case, 16)["facts"] == {"counterparty.confirmed_fraud": True, "f.out_count_10m": 2}
