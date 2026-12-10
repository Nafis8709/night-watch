"""Run a bounded competition-style simulation on a local Night Watch HTTP server."""

import argparse
import asyncio
import gzip
import json
import os
import sys
from collections import Counter
from pathlib import Path
from random import Random
from time import perf_counter
from urllib.parse import urlparse

from qa.generators.deterministic import bank_cases, rules_cases, schedules, validation_case
from qa.generators.feature_cases import PHRASES, feature_case
from qa.generators.interactions import interaction_cases, reserved_internal_trace
from qa.generators.judge_cases import card_boundary, grouped_payee, mixed_pressure, typed_grouped_history, undefined_history
from qa.generators.synthetic import generate
from qa.generators.wording import wording_cases
from qa.http import BASE_URL, OFFICIAL, client, dump, run_case
from qa.night0 import load

WAVE_LIMIT = 30


def curated():
    yield load(Path(os.getenv("NIGHT0", str(OFFICIAL)))) | {"family": "official"}
    for case in (*rules_cases(), *bank_cases(), *wording_cases(), *interaction_cases(), validation_case()):
        yield case | {"family": "contract"}
    for name in PHRASES:
        yield feature_case(name) | {"family": "history-keyword"}
    for case in schedules():
        if case["name"] != "gap-above-deadline":
            yield case | {"family": "delivery"}


def generated(start, nights):
    targeted = (mixed_pressure, grouped_payee, card_boundary, reserved_internal_trace)
    for index, seed in enumerate(range(start, start + nights)):
        position = index % 9
        if position < len(targeted):
            builder = targeted[position]
            case = builder(seed) | {"family": builder.__name__}
        else:
            count = Random(seed).randint(16, 44)
            case = generate(seed, count) | {"family": "random"}
        yield case | {"seed": seed}


def rule_edges(start, nights):
    for index, seed in enumerate(range(start, start + nights)):
        builder = typed_grouped_history if index % 5 == 4 else undefined_history
        yield builder(seed) | {"family": builder.__name__, "seed": seed}


def cohorts(cases, width=WAVE_LIMIT):
    """Reserve each night's largest wave so a queued seq can always obtain a connection."""
    group, occupied = [], 0
    for case in cases:
        capacity = max(map(len, case["batches"]))
        if capacity > width:
            raise ValueError(f"{case['name']} needs {capacity} simultaneous requests")
        if occupied + capacity > width:
            yield group
            group, occupied = [], 0
        group.append(case)
        occupied += capacity
    if group:
        yield group


async def simulate(cases, output, settings):
    totals, statuses, differences, primary = Counter(), Counter(), Counter(), Counter()
    families = {}
    progress = 100
    output.mkdir(parents=True)
    started = perf_counter()
    async with client() as api:
        health = await api.get("/health")
        if health.status_code != 200 or health.json() != {"status": "ok"}:
            raise RuntimeError("localhost target did not report healthy")
        with gzip.open(output / "cases.jsonl.gz", "wt", encoding="utf-8") as cases_file:
            for group in cohorts(cases):
                for case in group:
                    cases_file.write(json.dumps(case, ensure_ascii=False) + "\n")
                observed = await asyncio.gather(*(run_case(api, case) for case in group))
                for case, replies in zip(group, observed, strict=True):
                    family = families.setdefault(case["family"], Counter())
                    mismatches = [r for r in replies if r["differences"]]
                    for counter in (totals, family):
                        counter.update(
                            nights=1, deliveries=len(replies), differing_deliveries=len(mismatches), nights_with_differences=int(bool(mismatches))
                        )
                    for reply in replies:
                        statuses[str(reply["actual"]["status"])] += 1
                        differences.update(reply["differences"])
                    if mismatches:
                        first = mismatches[0]
                        signature = f"{case['family']} seq={first['seq']}: {', '.join(first['differences'])}"
                        primary[signature] += 1
                        dump(output / "failures" / f"{case['name']}.json", case | {"mismatches": mismatches})
                if totals["nights"] >= progress:
                    print(
                        f"{totals['nights']} nights, {totals['deliveries']} deliveries, {totals['nights_with_differences']} nights with mismatches",
                        file=sys.stderr,
                        flush=True,
                    )
                    progress += 100
    results = {
        "settings": settings,
        "target": BASE_URL,
        "totals": dict(totals),
        "families": families,
        "http_statuses": dict(statuses),
        "differences": differences,
        "first_mismatch_signatures": primary,
        "elapsed_seconds": round(perf_counter() - started, 3),
    }
    dump(output / "results.json", results)
    print(json.dumps(results, indent=2))
    return bool(totals["nights_with_differences"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261210, help="first generated night seed")
    parser.add_argument("--nights", type=int, default=1000, help="number of generated nights in addition to the fixed corpus")
    parser.add_argument("--generated-only", action="store_true", help="skip the fixed contract suite and Night 0")
    parser.add_argument("--rule-edges", action="store_true", help="concentrate generated nights on typed and undefined rule features")
    parser.add_argument("--output", type=Path, required=True, help="new directory for cases and results")
    args = parser.parse_args()
    if urlparse(BASE_URL).hostname not in ("127.0.0.1", "::1", "localhost"):
        parser.error("large judge simulations require a loopback target")
    if not 1 <= args.nights <= 10000:
        parser.error("--nights must be between 1 and 10000")
    if args.output.exists():
        parser.error("--output must be a new directory")
    settings = {
        "seed": args.seed,
        "generated_nights": args.nights,
        "curated": not args.generated_only,
        "profile": "rule-edges" if args.rule_edges else "mixed",
        "wave_limit": WAVE_LIMIT,
    }

    def cases():
        if not args.generated_only:
            yield from curated()
        builder = rule_edges if args.rule_edges else generated
        yield from builder(args.seed, args.nights)

    raise SystemExit(asyncio.run(simulate(cases(), args.output, settings)))


if __name__ == "__main__":
    main()
