"""Replay a persisted fixture against BASE_URL and print field-level mismatches."""

import argparse
import asyncio
import json
from pathlib import Path

from qa.http import client, run_case


async def replay(path):
    case = json.loads(path.read_text())
    async with client() as api:
        rows = await run_case(api, case)
    failed = [row for row in rows if row["differences"]]
    print(json.dumps(failed, ensure_ascii=False, indent=2))
    print(f"{len(rows)} deliveries, {len(failed)} mismatches")
    return bool(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    raise SystemExit(asyncio.run(replay(parser.parse_args().case)))
