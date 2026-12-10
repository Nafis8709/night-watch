"""Run controlled defects in temporary production copies against the real HTTP QA suite."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OFFICIAL = ROOT.parent / "RUET_AI_Hackathon/spec/Night_Watch_Night_0.json"
# Each change is required to match one site. Source in the checkout is read-only.
MUTANTS = {
    "reversed-gte": ("rules.py", '"gte": fact >= value', '"gte": fact <= value'),
    "no-debit": ("night.py", "self.balances[account] -= amount", "self.balances[account] -= 0"),
    "ignore-freeze": ("night.py", "if account in self.frozen:", "if False:"),
    "reprocess-duplicate": (
        "night.py",
        "return await asyncio.shield(slot.answer)",
        "if slot.answer.done() and event['type'] in MONEY_OUT:\n            return await self._process(slot)\n        return await asyncio.shield(slot.answer)",
    ),
    "ignore-payload-conflict": ("night.py", "elif slot.payload != payload:", "elif False:"),
    "reverse-priority": ("rules.py", '(r["priority"], r["id"])', '(-r["priority"], r["id"])'),
    "reverse-id": ("rules.py", '(r["priority"], r["id"])', '(r["priority"], tuple(-ord(c) for c in r["id"]))'),
    "ignore-stop": ("rules.py", 'if rule["stop"]:', "if False:"),
    "give-up-immediately": ("night.py", "if remaining <= 0:", "if True:"),
    "received-at-history": ("night.py", 'datetime.fromisoformat(event["ts"])', 'datetime.fromisoformat(event["received_at"])'),
    "received-at-capacity": ("night.py", 'hour = event["ts"][:13]', 'hour = event["received_at"][:13]'),
    "received-at-hour-fact": ("keywords.py", 'int(event["ts"][11:13])', 'int(event["received_at"][11:13])'),
    "exclude-window-edge": ("keywords.py", "when < start:", "when <= start:"),
    "drop-new-payee-filter": ("keywords.py", '"new_payee": lambda e: get(e, "counterparty.first_seen") is None,', '"new_payee": lambda e: True,'),
    "drop-small-card-filter": ("keywords.py", 'e["amount"] <= 100', 'e["amount"] <= 1000'),
    "raise-big-device-threshold": ("keywords.py", 'e["amount"] >= 10000', 'e["amount"] >= 10001'),
    "collapse-device-customer-key": (
        "keywords.py",
        'Feature("count", L, DEVICE, 30, where="failed")',
        'Feature("count", L, CUSTOMER, 30, where="failed")',
    ),
    "lose-internal-overflow-credit": (
        "night.py",
        "else:\n                self._credit_receiver(event)",
        'elif reasons != ["HOLD_CAPACITY_EXCEEDED"]:\n                self._credit_receiver(event)',
    ),
    "ignore-latest-cashout-memo": (
        "keywords.py",
        'Feature("last", ("TRANSFER", "MFS_CASHOUT"), ACCOUNT, field="memo")',
        'Feature("last", ("TRANSFER",), ACCOUNT, field="memo")',
    ),
    "round-instead-of-floor-percent": (
        "keywords.py",
        'event["amount"] * 100 // max(1, event["customer"]["avg_monthly_out"])',
        'round(event["amount"] * 100 / max(1, event["customer"]["avg_monthly_out"]))',
    ),
    "ignore-beneficiary-target": ("keywords.py", ' and past["beneficiary"]["account_id"] == payee', ""),
    "ignore-transfer-fraud-on-decline": (
        "night.py",
        'if fraud and ref["type"] == "TRANSFER":',
        'if fraud and ref["type"] == "TRANSFER" and self.slots[ref_seq].answer.result()[1]["decision"] != "DECLINE":',
    ),
    "ignore-new-ast": (
        "rules.py",
        'return all(holds(c, fact_of) for c in cond["all"])',
        'return all(holds(c, fact_of) for c in cond["all"]) if len(cond["all"]) < 3 else True',
    ),
}

# Each profile includes a pre-existing test so both suite versions exercise the mutation.
PROFILES = {
    "reversed-gte": "contract and gte",
    "no-debit": "holds-freeze-verdicts or available_never_negative",
    "ignore-freeze": "holds-freeze-verdicts",
    "reprocess-duplicate": "reverse-rush-duplicates-updates or history-includes-declines",
    "ignore-payload-conflict": "reverse-rush-duplicates-updates or concurrent_conflict",
    "reverse-priority": "priority-stop-disabled",
    "reverse-id": "priority-stop-disabled",
    "ignore-stop": "priority-stop-disabled or nested-five-levels",
    "give-up-immediately": "gap-below-deadline",
    "received-at-history": "card_30m or out_count_10m or official_night0",
    "received-at-capacity": "hour-uses-event-time",
    "received-at-hour-fact": "builtin-txn.hour",
    "exclude-window-edge": "card_30m or out_count_10m",
    "drop-new-payee-filter": "out_new_sum_90m",
    "drop-small-card-filter": "small_card_10m",
    "raise-big-device-threshold": "dev_big_60m",
    "collapse-device-customer-key": "dev_fail_30m",
    "lose-internal-overflow-credit": "holds-freeze-verdicts or reserved_internal_trace",
    "ignore-latest-cashout-memo": "last_out_memo",
    "round-instead-of-floor-percent": "builtin-txn.amount_pct_of_monthly_avg",
    "ignore-beneficiary-target": "builtin-counterparty.mins_since_beneficiary_add or beneficiary-scopes",
    "ignore-transfer-fraud-on-decline": "internal-immediate-and-payee-fraud or declined-payee-fraud",
    "ignore-new-ast": "spoken-three-conditions or nested-five-levels",
}


def patch(app, name):
    relative, old, new = MUTANTS[name]
    path = app / relative
    source = path.read_text()
    if source.count(old) != 1:
        raise ValueError(f"{name}: expected exactly one mutation site in {relative}")
    path.write_text(source.replace(old, new))


def results_from(xml):
    failures = []
    for case in ET.parse(xml).iter("testcase"):
        for kind in ("failure", "error"):
            entry = case.find(kind)
            if entry is not None:
                message = entry.get("message", "")
                classification = "assertion" if kind == "failure" and "AssertionError" in message else kind
                failures.append({"case": case.get("classname") + "::" + case.get("name"), "kind": classification, "message": message[:750]})
    return failures


def run(name, suite, output, selection):
    (output / name).mkdir()
    log = output / name
    with tempfile.TemporaryDirectory(prefix="night-watch-mutant-") as temporary:
        temporary = Path(temporary)
        shutil.copytree(ROOT / "app", temporary / "app", ignore=shutil.ignore_patterns("__pycache__"))
        if name != "control":
            patch(temporary / "app", name)
        # Inherit a bound ephemeral socket to avoid a port-selection race.
        with socket.socket() as listener, (log / "server.log").open("w") as server_log:
            listener.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            server = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--fd", str(listener.fileno()), "--no-access-log"],
                cwd=temporary,
                pass_fds=(listener.fileno(),),
                stdout=server_log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(80):
                    if server.poll() is not None:
                        raise RuntimeError(f"{name}: server exited; see {server_log.name}")
                    try:
                        with urllib.request.urlopen(url + "/health", timeout=0.2) as reply:
                            if json.load(reply) == {"status": "ok"}:
                                break
                    except (OSError, urllib.error.URLError):
                        time.sleep(0.05)
                else:
                    raise RuntimeError(f"{name}: server never became healthy")
                env = dict(os.environ, BASE_URL=url, QA_ARTIFACTS=str(log / "artifacts"), NIGHT0=os.environ.get("NIGHT0", str(OFFICIAL)))
                xml = log / "pytest.xml"
                with (log / "pytest.log").open("w") as pytest_log:
                    result = subprocess.run(
                        [sys.executable, "-m", "pytest", "-q", "qa/tests", "--tb=short", f"--junitxml={xml}", "-k", selection],
                        cwd=suite,
                        env=env,
                        stdout=pytest_log,
                        stderr=subprocess.STDOUT,
                        timeout=100,
                        check=False,
                    )
                if result.returncode not in (0, 1) or not xml.exists():
                    raise RuntimeError(f"{name}: QA runner failed; see {pytest_log.name}")
                return results_from(xml)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("mutants", nargs="*", metavar="MUTANT")
    args = parser.parse_args()
    chosen = args.mutants or list(MUTANTS)
    if unknown := set(chosen) - MUTANTS.keys():
        parser.error(f"unknown mutants: {', '.join(sorted(unknown))}")
    output = args.output.resolve()
    output.mkdir(parents=True)
    suite = args.suite.resolve()
    baseline = run("control", suite, output, " or ".join(f"({PROFILES[name]})" for name in chosen))
    known = {row["case"] for row in baseline}
    summary = {"baseline_failures": baseline, "mutants": {}}
    for name in chosen:
        detected = [row for row in run(name, suite, output, PROFILES[name]) if row["case"] not in known]
        assertion = [row for row in detected if row["kind"] == "assertion"]
        outcome = "detected" if assertion else "inconclusive" if detected else "survived"
        summary["mutants"][name] = {"outcome": outcome, "selection": PROFILES[name], "failures": detected}
        (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"{name}: {outcome} ({len(assertion)} new assertions)", flush=True)


if __name__ == "__main__":
    main()
