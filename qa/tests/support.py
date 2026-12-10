import asyncio
import os
from pathlib import Path

from qa.http import ROOT, client, dump, run_case

ARTIFACTS = Path(os.getenv("QA_ARTIFACTS", str(ROOT / "failures")))


async def evaluate(case):
    async with client() as api:
        result = await run_case(api, case)
    failed = [row for row in result if row["differences"]]
    if failed:
        dump(ARTIFACTS / "observed" / f"{case['name']}.json", case | {"mismatches": failed})
    return failed


def assert_case(case):
    failures = asyncio.run(evaluate(case))
    assert not failures, (
        f"{case['name']}: {[(row['seq'], row['differences']) for row in failures]} (details in {ARTIFACTS / 'observed' / (case['name'] + '.json')})"
    )
