"""Replay Night 0 using the supplied wave metadata and official expectations."""

import asyncio
import json
import os
from pathlib import Path

from qa.http import OFFICIAL, ROOT, client, dump, run_case


def load(path):
    night = json.loads(path.read_text())
    deliveries = iter(night["deliveries"])
    waves = iter(night["waves"])
    batches = []

    def delivery(row, delay=0):
        return {"event": row["event"], "expected": {"status": row["status"], "body": row["body"]}, "delay": delay}

    for row in deliveries:
        if row["wave"] == "seq":
            batches.append([delivery(row)])
            continue
        order = next(waves)["order"]
        by_seq = {item["event"]["seq"]: item for item in [row, *(next(deliveries) for _ in order[1:])]}
        batches.append([delivery(by_seq[seq], offset * 0.04) for offset, seq in enumerate(order)])
    return {"name": "night0", "batches": batches}


async def execute():
    case = load(Path(os.getenv("NIGHT0", str(OFFICIAL))))
    async with client() as api:
        health = await api.get("/health")
        assert (health.status_code, health.json()) == (200, {"status": "ok"})
        rows = await run_case(api, case)
    for row in rows:
        expected = row["expected"]["body"].get("explanation")
        if expected is not None:
            row["exact_explanation_match"] = row["actual"]["body"].get("explanation") == expected
    dump(ROOT / "failures/night0-results.json", rows)
    return rows


if __name__ == "__main__":
    rows = asyncio.run(execute())
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    raise SystemExit(any(row["differences"] for row in rows))
