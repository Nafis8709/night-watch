"""Shared real-HTTP transport and judge comparisons."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import gettempdir
from time import perf_counter
from uuid import uuid4

import httpx

from qa.oracle.features import BUILTINS, FEATURES

ROOT = Path(__file__).resolve().parent
OFFICIAL = ROOT.parent.parent / "RUET_AI_Hackathon/spec/Night_Watch_Night_0.json"
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8765")
ARTIFACTS = Path(os.getenv("QA_ARTIFACTS", str(Path(gettempdir()) / "night-watch-qa")))
FACT_KEYS = BUILTINS | {f"f.{name}" for name in FEATURES}


def client(timeout=8):
    return httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=timeout,
        trust_env=False,
        limits=httpx.Limits(max_connections=128, max_keepalive_connections=64),
    )


def response(status, body):
    return {"status": status, "body": body}


async def post(api, event, delay=0):
    await asyncio.sleep(delay)
    started = perf_counter()
    try:
        async with asyncio.timeout(8):
            if isinstance(event, str):
                reply = await api.post("/decide", content=event, headers={"content-type": "application/json"})
            else:
                reply = await api.post("/decide", json=event)
    except TimeoutError as exc:
        raise httpx.ReadTimeout("whole-request deadline exceeded") from exc
    try:
        body = reply.json()
    except ValueError:
        body = reply.text
    return response(reply.status_code, body) | {"seconds": perf_counter() - started}


def new_session():
    return "qa-" + uuid4().hex


def json_value(value):
    # Preserve JSON distinctions such as true versus 1 in both graded and replayed fields.
    return json.dumps(value, sort_keys=True)


def differences(expected, actual):
    if expected["status"] != actual["status"]:
        return ["HTTP status"]
    want, got = expected["body"], actual["body"]
    if not isinstance(got, dict):
        return ["JSON object"]
    if expected["status"] != 200:
        return [] if want == got else ["error body"]
    fields = []
    for key in ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"):
        # Serialized values distinguish True from 1, which Python equality conflates.
        default = {} if key == "facts" else None
        if key not in want and key not in ("balance_after", "facts"):
            continue
        actual_value = got.get(key, default)
        if key == "facts" and isinstance(actual_value, dict):
            # Unknown keywords may be omitted or echoed as null (RL §1.6, PS §8.2).
            actual_value = {
                name: value for name, value in actual_value.items() if value is not None or name in FACT_KEYS or name.startswith("event.")
            }
        if json_value(actual_value) != json_value(want.get(key, default)):
            fields.append(key)
    if "balance_after" in want and (not isinstance(got.get("explanation"), str) or not got["explanation"].strip()):
        fields.append("explanation")
    return fields


async def run_case(api, case, session_id=None):
    """Batches run sequentially; deliveries within a batch run concurrently."""
    session_id = session_id or new_session()
    observations = []
    seen = {}
    for batch in case["batches"]:
        jobs = []
        for delivery in batch:
            event = delivery["event"]
            if isinstance(event, dict) and "session_id" in event and not delivery.get("foreign_session"):
                event = event | {"session_id": session_id}
            jobs.append(post(api, event, delivery.get("delay", 0)))
        replies = await asyncio.gather(*jobs, return_exceptions=True)
        for delivery, actual in zip(batch, replies, strict=True):
            expected = delivery["expected"]
            if isinstance(actual, httpx.RequestError):
                fields = ["timeout" if isinstance(actual, httpx.TimeoutException) else "transport error"]
                actual = {"status": None, "body": None, "error": str(actual)}
            elif isinstance(actual, BaseException):
                raise actual
            else:
                fields = differences(expected, actual)
                if isinstance(delivery["event"], dict) and expected["status"] in (200, 422):
                    key = json_value(delivery["event"])
                    answer = json_value(response(actual["status"], actual["body"]))
                    if seen.setdefault(key, answer) != answer:
                        fields.append("exact duplicate response")
                lower, upper = delivery.get("seconds_min", 0), delivery.get("seconds_max", 8)
                if not lower <= actual["seconds"] <= upper:
                    fields.append("latency")
            observations.append(
                {
                    "seq": delivery["event"].get("seq") if isinstance(delivery["event"], dict) else None,
                    "expected": expected,
                    "actual": actual,
                    "differences": fields,
                }
            )
    return observations


def dump(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
