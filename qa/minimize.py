"""Remove extraneous events from a sequential differential failure and recheck via HTTP."""

import argparse
import asyncio
import json
from copy import deepcopy
from pathlib import Path

from qa.generators.scenario import delivery
from qa.http import client, dump, json_value, run_case
from qa.oracle.model import Night


def rebuild(case, rows):
    seq_map = {row["event"]["seq"]: index for index, row in enumerate(rows, 1)}
    rules_by_seq = case["structured_rules"]
    night = Night()
    batches, rebuilt_rules = [], {}
    for row in rows:
        original = row["event"]
        old = original["seq"]
        event = deepcopy(original)
        event["seq"] = seq_map[old]
        if event["type"] == "ANALYST_VERDICT":
            reference = event["ref_seq"]
            event["ref_seq"] = seq_map.get(reference, len(rows) + 1)
        rules = rules_by_seq.get(str(old))
        if rules is not None:
            rebuilt_rules[str(event["seq"])] = rules
        expected = night.accept(event, rules, row["expected"]["status"] == 422)
        batches.append([delivery(event, expected)])
    return {**case, "batches": batches, "structured_rules": rebuilt_rules}


async def reduce(case, target, field):
    if any(len(batch) != 1 or batch[0]["expected"]["status"] not in (200, 422) for batch in case["batches"]):
        raise ValueError("use a sequential fixture without invalid deliveries")
    rows = [batch[0] for batch in case["batches"]]
    sequences = [row["event"]["seq"] for row in rows]
    if sequences != list(range(1, len(rows) + 1)) or target not in sequences:
        raise ValueError("use a contiguous sequence starting at 1 and an existing target")
    removed = {case_key: case_value for case_key, case_value in case.items() if case_key not in ("mismatches",)}
    async with client() as api:

        async def check(candidates):
            probe = rebuild(removed, candidates)
            index = next(i for i, row in enumerate(candidates) if row["event"]["seq"] == target)
            hits = await run_case(api, probe)
            return probe, hits[index]

        probe, result = await check(rows)
        if field not in result["differences"]:
            raise ValueError(f"{field} mismatch did not reproduce")
        expected_field = json_value(result["expected"]["body"].get(field))
        original_statuses = result["expected"]["status"], result["actual"]["status"]
        changed = True
        while changed:
            changed = False
            for row in rows[1:-1]:
                if row["event"]["seq"] == target:
                    continue
                if any(
                    candidate["event"]["type"] == "ANALYST_VERDICT"
                    and candidate["event"]["ref_seq"] == row["event"]["seq"] < candidate["event"]["seq"]
                    for candidate in rows
                ):
                    continue
                trial = [candidate for candidate in rows if candidate is not row]
                reduced, new_result = await check(trial)
                if (
                    field in new_result["differences"]
                    and expected_field == json_value(new_result["expected"]["body"].get(field))
                    and original_statuses == (new_result["expected"]["status"], new_result["actual"]["status"])
                ):
                    rows, probe, result = trial, reduced, new_result
                    changed = True
                    break
    return probe | {"minimal_observation": result, "name": probe["name"] + "-minimized"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--seq", type=int, required=True)
    parser.add_argument("--field", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.case.read_text())
    minimized = asyncio.run(reduce(data, args.seq, args.field))
    dump(args.output, minimized)
    print(f"{len(data['batches'])} -> {len(minimized['batches'])} deliveries")
