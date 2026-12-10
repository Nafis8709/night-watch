"""Valid fixtures and expected outputs, independent of the HTTP implementation."""

from datetime import datetime, timedelta, timezone

from qa.generators.rules import ruleset, wire
from qa.oracle.model import Night

CLOCK = datetime(2026, 12, 10, 22, tzinfo=timezone(timedelta(hours=6)))


def ts(seconds):
    return (CLOCK + timedelta(seconds=seconds)).isoformat()


def envelope(seq, kind, seconds=None, **fields):
    when = seq * 10 if seconds is None else seconds
    return {"session_id": "fixture", "seq": seq, "type": kind, "ts": ts(when), "received_at": ts(when)} | fields


def customer(n):
    return {
        "id": f"C-{n}",
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 500,
        "last_active_days": 2,
        "avg_monthly_out": 2000,
        "home_geo": "Rajshahi",
    }


def event(seq, kind, seconds=None, n=1, amount=10, **changes):
    base = {
        "TRANSFER": {
            "rail": "NPSB",
            "device_id": "D-1",
            "geo": "Dhaka",
            "counterparty": {"account_id": "X-1", "bank": "Eastern Bank", "name": "Payee", "first_seen": None},
        },
        "MFS_CASHOUT": {"agent_id": "Agent-1", "geo": "Dhaka"},
        "CARD_TXN": {"card_id": f"Card-{n}", "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"}, "entry_mode": "POS"},
        "BILL_PAY": {"biller_category": "ELECTRICITY"},
        "SALARY_CREDIT": {"source": "Employer"},
        "REMITTANCE_IN": {"source_country": "MY"},
        "LOGIN": {"device_id": "D-1", "geo": "Dhaka", "success": False},
        "DEVICE_CHANGE": {"old_device_id": "D-0", "new_device_id": "D-1"},
        "PASSWORD_RESET": {"device_id": "D-1", "method": "SMS_OTP"},
        "SIM_SWAP": {},
        "BENEFICIARY_ADD": {"beneficiary": {"account_id": "X-1", "bank": "Eastern Bank", "name": "Payee"}},
    }[kind]
    base["customer"] = customer(n)
    if kind in ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN"):
        base.update(account_id=f"A-{n}", amount=amount)
    return envelope(seq, kind, seconds, **(base | changes))


def internal(seq, n=1, destination=2, **changes):
    return event(
        seq,
        "TRANSFER",
        n=n,
        rail="INTERNAL",
        counterparty={"account_id": f"A-{destination}", "bank": "Byte City Bank", "name": "Payee", "first_seen": None},
        **changes,
    )


def verdict(seq, ref, outcome, seconds=None):
    return envelope(seq, "ANALYST_VERDICT", seconds, ref_seq=ref, verdict=outcome)


def delivery(e, expected, **schedule):
    return {"event": e, "expected": expected, **schedule}


def error(e, code, status=400, **schedule):
    return delivery(e, {"status": status, "body": {"error": code}}, **schedule)


class Scenario:
    def __init__(self, name, rules=None, balances=(1000, 1000, 1000), capacity=10, fails=False):
        self.name = name
        self.night = Night()
        self.rules = {}
        self.batches = []
        rules = rules or ruleset()
        self.add(
            envelope(
                1,
                "SESSION_START",
                0,
                config={
                    "night_start": ts(0),
                    "night_end": ts(10 * 3600),
                    "hold_capacity_per_hour": capacity,
                    "gap_timeout_ms": 1500,
                    "accounts": [{"account_id": f"A-{i}", "customer_id": f"C-{i}", "balance": b} for i, b in enumerate(balances, 1)],
                    "rules": wire(rules),
                },
            ),
            rules,
            fails,
        )

    def item(self, e, rules=None, fails=False):
        if self.night.events and (e["seq"] <= self.night.events[-1]["seq"] or e["ts"] <= self.night.events[-1]["ts"]):
            raise ValueError(f"{self.name}: the oracle expects unique events in increasing seq and ts")
        if e["received_at"] < e["ts"]:
            raise ValueError(f"{self.name}: received_at must be at or after ts")
        if rules is not None:
            self.rules[str(e["seq"])] = rules
        return delivery(e, self.night.accept(e, rules, fails))

    def add(self, e, rules=None, fails=False):
        row = self.item(e, rules, fails)
        self.batches.append([row])
        return row

    def update(self, seq, rules, seconds=None, fails=False):
        return self.add(envelope(seq, "RULES_UPDATE", seconds, rules=wire(rules)), rules, fails)

    def end(self, seq, seconds=None):
        self.add(envelope(seq, "SESSION_END", seconds))
        return self.case()

    def case(self):
        return {"name": self.name, "structured_rules": self.rules, "batches": self.batches}
