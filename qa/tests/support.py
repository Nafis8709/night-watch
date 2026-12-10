import asyncio

from qa.http import ARTIFACTS, client, dump, run_case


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
