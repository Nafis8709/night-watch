"""Seeded nights combining spoken rules, unusual memos, histories and arrival waves."""

from argparse import ArgumentParser
from random import Random

from qa.generators.rules import leaf, rule, ruleset, wire
from qa.generators.scenario import Scenario, envelope, event, internal, verdict
from qa.http import ROOT, dump


def generate(seed, count=60, waves=True):
    rng = Random(seed)
    if not 1 <= count < 36000:
        raise ValueError("event count must be between 1 and 35999")
    seconds_per_step = min(120, 35999 // count)
    amount_cutoff = rng.choice([1, 10, 50, 100, 1000])
    condition = {
        "all": [
            leaf("event.amount", rng.choice(["gt", "gte", "lt", "lte"]), amount_cutoff),
            {
                "any": [
                    leaf("event.memo", "contains_any", ["gift", "টাকা", "é"]),
                    leaf("event.memo", "is_missing"),
                ]
            },
        ]
    }
    decision = rng.choice(["HOLD", "DECLINE", "APPROVE"])
    reason = rng.choice(["MULE_ACTIVITY", "CARD_TESTING", "SOCIAL_ENGINEERING_SCAM"])

    def outcome(ast, **options):
        return rule(ast, decision=decision, reason=reason, **options)

    failed_minutes = rng.choice([20, 30, 45, 60])
    failures = leaf(f"f.failed_logins_{failed_minutes}m", "gte", rng.randint(1, 3)) | {
        "phrase": f"the number of earlier failed logins by the same customer in the {failed_minutes} minutes before this event"
    }
    first = ruleset(
        outcome(
            condition,
            id="B",
            priority=1,
            stop=rng.choice([True, False]),
            freeze=decision == "DECLINE" and rng.choice([False, True]),
            outcome_first=rng.choice([False, True]),
        ),
        outcome(failures, id="A", priority=1, stop=False),
        outcome(leaf("txn.hour", "gte", 23), id="C", priority=10, enabled=rng.choice([True, False])),
    )
    second = ruleset(
        rule(leaf("counterparty.confirmed_fraud", "eq", True), decision="DECLINE", reason="ACCOUNT_TAKEOVER"),
        default=rng.choice(["APPROVE", "HOLD"]),
        version="R2",
    )
    s = Scenario(f"seed-{seed}-n{count}", first, balances=(2500, 500, 3000), capacity=rng.randint(1, 5))
    pending = []
    elapsed = 0
    kinds = [
        "TRANSFER",
        "INTERNAL",
        "MFS_CASHOUT",
        "BILL_PAY",
        "CARD_TXN",
        "LOGIN",
        "SALARY_CREDIT",
        "REMITTANCE_IN",
        "SIM_SWAP",
        "DEVICE_CHANGE",
        "BENEFICIARY_ADD",
        "PASSWORD_RESET",
        "ANALYST_VERDICT",
    ]
    money = ["TRANSFER", "INTERNAL", "MFS_CASHOUT", "BILL_PAY", "CARD_TXN", "SALARY_CREDIT", "REMITTANCE_IN"]
    for seq in range(2, count + 2):
        elapsed += rng.randint(1, seconds_per_step)
        kind = rng.choice(kinds + money)
        actor, amount = rng.randint(1, 3), rng.choice([1, 9, 10, 11, 50, 100, 250, 2500, 3000])
        memo = rng.choice([None, "gift", "Cafe\u0301", "টাকা", "", "ordinary"])
        if seq == count // 2 + 2:
            row = s.item(envelope(seq, "RULES_UPDATE", elapsed, rules=wire(second)), second)
        elif kind == "ANALYST_VERDICT":
            row = s.item(verdict(seq, rng.randint(1, seq + 2), rng.choice(["FRAUD", "LEGIT"]), elapsed))
        elif kind == "INTERNAL":
            row = s.item(internal(seq, n=actor, destination=actor % 3 + 1, seconds=elapsed, amount=amount, memo=memo))
        else:
            extra = {"memo": memo} if kind in ("TRANSFER", "MFS_CASHOUT") else {}
            if kind == "LOGIN":
                extra["success"] = rng.choice([True, False])
            row = s.item(event(seq, kind, elapsed, n=actor, amount=amount, **extra))
        pending.append(row)
        if not waves or len(pending) >= 5 or seq == count + 1:
            if waves:
                rng.shuffle(pending)
                if rng.randrange(3) == 0:
                    pending.append(rng.choice(pending))
            s.batches.append([item | {"delay": index * 0.003} for index, item in enumerate(pending)])
            pending = []
    return s.end(count + 2, elapsed + 1) | {"seed": seed, "events": count}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--nights", type=int, default=1)
    parser.add_argument("--sequential", action="store_true")
    parser.add_argument("--output", default=str(ROOT / "cases"))
    args = parser.parse_args()
    from pathlib import Path

    if args.count < 1 or args.nights < 1:
        parser.error("--count and --nights must be positive")
    for seed in range(args.seed, args.seed + args.nights):
        case = generate(seed, args.count, not args.sequential)
        suffix = "-seq" if args.sequential else ""
        path = Path(args.output) / f"{case['name']}{suffix}.json"
        dump(path, case)
        print(path)


if __name__ == "__main__":
    main()
