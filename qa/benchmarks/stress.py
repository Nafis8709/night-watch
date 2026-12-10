"""Bounded localhost workload with history, concurrent nights and end-to-end latency."""

import argparse
import asyncio
import json
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.parse import urlparse

import httpx

from qa.generators.rules import leaf, rule, ruleset, wire
from qa.generators.scenario import Scenario, envelope, event
from qa.http import ARTIFACTS, BASE_URL, client, dump, new_session, post

METRIC = "f.out_count_30m"
SPOKEN = (
    "the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
    "from the same account in the 30 minutes before this event"
)


def memory(pid):
    if pid is None:
        return None
    try:
        status = Path(f"/proc/{pid}/status").read_text()
        return int(next(line.split()[1] for line in status.splitlines() if line.startswith("VmRSS:")))
    except (OSError, StopIteration):
        return None


def percentile(sorted_values, fraction):
    return sorted_values[ceil(fraction * len(sorted_values)) - 1]


async def measure(api, label, batches, check, pid):
    latencies = []
    statuses = {}
    timeouts = wrong = network_errors = 0
    memory_before = memory(pid)
    start = perf_counter()
    for batch in batches:
        replies = await asyncio.gather(*(post(api, request) for request in batch), return_exceptions=True)
        for request, reply in zip(batch, replies, strict=True):
            if isinstance(reply, httpx.TimeoutException):
                timeouts += 1
            elif isinstance(reply, httpx.HTTPError):
                network_errors += 1
            elif isinstance(reply, BaseException):
                raise reply
            else:
                status = reply["status"]
                statuses[status] = statuses.get(status, 0) + 1
                latencies.append(reply["seconds"] * 1000)
                wrong += status == 200 and not check(request, reply["body"])
    elapsed = perf_counter() - start
    attempted = sum(len(batch) for batch in batches)
    latencies.sort()
    return {
        "phase": label,
        "requests": attempted,
        "elapsed_s": elapsed,
        "requests_per_s": attempted / elapsed,
        "statuses": statuses,
        "timeouts": timeouts,
        "network_errors": network_errors,
        "wrong_200": wrong,
        "p50_ms": median(latencies) if latencies else None,
        "p95_ms": percentile(latencies, 0.95) if latencies else None,
        "p99_ms": percentile(latencies, 0.99) if latencies else None,
        "max_ms": max(latencies, default=None),
        "rss_before_kib": memory_before,
        "rss_after_kib": memory(pid),
    }


def start_event(session_id, compiled=None):
    config = Scenario("bench", balances=(1000000,)).batches[0][0]["event"]["config"]
    if compiled:
        config["rules"] = wire(compiled)
    return envelope(1, "SESSION_START", 0, config=config) | {"session_id": session_id}


def bound(seq, sid):
    return event(seq, "BILL_PAY", seconds=seq, amount=1) | {"session_id": sid}


def money_ok(request, body):
    return isinstance(body, dict) and body.get("decision") == "APPROVE" and (body.get("balance_after") == 1000000 - (request["seq"] - 1))


async def bench(depths, populations, width, pid):
    results = []
    reads = ruleset(rule(leaf(METRIC, "lt", -1) | {"phrase": SPOKEN}))
    async with client() as api:
        health = await api.get("/health", timeout=90)
        health.raise_for_status()
        assert health.json() == {"status": "ok"}
        sid = new_session()
        assert (await post(api, start_event(sid, reads)))["status"] == 200
        cursor = 2
        for depth in depths:
            while cursor < depth + 2:
                batch = [bound(seq, sid) for seq in range(cursor, min(cursor + width, depth + 2))]
                outcome = await asyncio.gather(*(post(api, e) for e in batch))
                assert all(r["status"] == 200 for r in outcome)
                cursor += len(batch)
            end = cursor + 90
            batches = [[bound(seq, sid) for seq in range(lo, min(lo + width, end))] for lo in range(cursor, end, width)]
            results.append(
                await measure(
                    api,
                    f"history~{depth}",
                    batches,
                    lambda req, body: money_ok(req, body) and body.get("facts") == {METRIC: min(req["seq"] - 2, 1800)},
                    pid,
                )
            )
            cursor = end
        assert (await post(api, envelope(cursor, "SESSION_END", cursor) | {"session_id": sid}))["status"] == 200
        sessions = []
        for population in populations:
            while len(sessions) < population:
                new = [new_session() for _ in range(min(width, population - len(sessions)))]
                started = await asyncio.gather(*(post(api, start_event(sid)) for sid in new))
                assert all(r["status"] == 200 for r in started)
                sessions.extend((sid, 2) for sid in new)
            batches = []
            for _ in range(6):
                for first in range(0, len(sessions), width):
                    wave = []
                    for index in range(first, min(first + width, len(sessions))):
                        sid, seq = sessions[index]
                        wave.append(bound(seq, sid))
                        sessions[index] = sid, seq + 1
                    batches.append(wave)
            results.append(await measure(api, f"open-sessions={population}", batches, money_ok, pid))
        ended = [envelope(seq, "SESSION_END", seq) | {"session_id": sid} for sid, seq in sessions]
        for i in range(0, len(ended), width):
            replies = await asyncio.gather(*(post(api, e) for e in ended[i : i + width]))
            assert all(r["status"] == 200 for r in replies)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depths", nargs="+", type=int, default=[100, 1000, 5000, 15000])
    parser.add_argument("--sessions", nargs="+", type=int, default=[1, 30, 150])
    parser.add_argument("--width", type=int, default=30)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--output", type=Path, default=ARTIFACTS / "benchmark-results.json")
    args = parser.parse_args()
    if urlparse(BASE_URL).hostname not in ("127.0.0.1", "::1", "localhost"):
        parser.error("stress runs require localhost")
    if not 1 <= args.width <= 128 or not 1 <= min(args.depths + args.sessions) or max(args.depths) > 30000 or max(args.sessions) > 500:
        parser.error("bounds: up to 30000 history events, 500 sessions and width 128")
    if args.depths != sorted(args.depths) or args.sessions != sorted(args.sessions):
        parser.error("history depths and session counts must be ascending")
    stats = asyncio.run(bench(args.depths, args.sessions, args.width, args.pid))
    dump(args.output, stats)
    print(json.dumps(stats, indent=2))
    raise SystemExit(any(row["timeouts"] or row["network_errors"] or row["wrong_200"] or set(row["statuses"]) != {200} for row in stats))


if __name__ == "__main__":
    main()
