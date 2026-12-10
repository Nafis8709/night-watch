"""Replays the organisers' practice night and compares every response.

The file is not part of the repository; point NIGHT0 at it. BASE_URL tests a running server.
"""

import json
import os
from pathlib import Path

import pytest

from tests.helpers import send_all

NIGHT0 = Path(
    os.environ.get(
        "NIGHT0",
        Path(__file__).parents[2] / "problem-pack/problem_set/Night_Watch_Night_0.json",
    )
)


@pytest.mark.skipif(not NIGHT0.exists(), reason="practice night not available")
def test_practice_night():
    night = json.loads(NIGHT0.read_text(encoding="utf-8"))
    deliveries = night["deliveries"]
    batches, order = [], night["waves"][0]["order"]
    block = {d["event"]["seq"]: d for d in deliveries if d["wave"] == "ooo"}
    for d in deliveries:
        if d["wave"] != "ooo":
            batches.append([d])
        elif block:
            batches.append([block[s] for s in order])
            block = {}
    events = [[d["event"] for d in b] for b in batches]
    expected = {d["event"]["seq"]: d for d in deliveries}
    for event, status, body in send_all(events):
        want = expected[event["seq"]]
        assert status == want["status"]
        for key in (
            "decision",
            "reason_codes",
            "matched_rules",
            "actions",
            "balance_after",
            "facts",
        ):
            assert body.get(key) == want["body"].get(key), (event["seq"], key)
