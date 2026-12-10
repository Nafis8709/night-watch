"""Exact evaluation of compiled rules (Rule Language sections 1.2 to 1.5)."""

import unicodedata

from app.keywords import REPORTED, compute_fact

STRICTNESS = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def _kind(v):
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    return "string" if isinstance(v, str) else "other"


def _same(a, b):
    return _kind(a) == _kind(b) and a == b


def _fold(s):
    return unicodedata.normalize("NFC", s).lower()


def compare(fact, op, value):
    if op == "is_missing":
        return fact is None
    if fact is None:
        return False
    if op == "eq":
        return _same(fact, value)
    if op == "neq":
        return _kind(fact) == _kind(value) and fact != value
    if op in ("gt", "gte", "lt", "lte"):
        if _kind(fact) != "number" or _kind(value) != "number":
            return False
        return {"gt": fact > value, "gte": fact >= value, "lt": fact < value, "lte": fact <= value}[op]
    if not isinstance(value, list):
        return False
    if op == "in":
        return any(_same(fact, v) for v in value)
    if op == "not_in":
        return not any(_same(fact, v) for v in value)
    if op == "contains_any" and isinstance(fact, str):
        text = _fold(fact)
        return any(isinstance(v, str) and _fold(v) in text for v in value)
    return False


def holds(cond, fact_of):
    if "all" in cond:
        return all(holds(c, fact_of) for c in cond["all"])
    if "any" in cond:
        return any(holds(c, fact_of) for c in cond["any"])
    if "not" in cond:
        return not holds(cond["not"], fact_of)
    return compare(fact_of(cond["fact"]), cond["op"], cond.get("value"))


def facts_read(cond):
    """Keywords in a condition, in reading order."""
    if "not" in cond:
        return facts_read(cond["not"])
    if "fact" in cond:
        return [cond["fact"]]
    return [f for c in cond.get("all", cond.get("any", [])) for f in facts_read(c)]


def combine(matched, default):
    """SPEC A1 and A2: the strictest decision wins, and only the rules with that decision give reasons."""
    if not matched:
        return default["decision"], [default["reason"]]
    decision = max((r["then"]["decision"] for r in matched), key=STRICTNESS.__getitem__)
    winners = [r["then"]["reason"] for r in matched if r["then"]["decision"] == decision]
    reasons = list(dict.fromkeys(reason for reason in winners if reason != "NONE"))
    return decision, reasons or ["NONE"]


class Ruleset:
    """Enabled, compiled rules in evaluation order. Each rule has id, priority, when, then, stop."""

    def __init__(self, rules, default):
        self.rules = sorted(rules, key=lambda r: (r["priority"], r["id"]))
        self.default = default
        read = [f for r in self.rules for f in facts_read(r["when"]) if f in REPORTED]
        self.reported = list(dict.fromkeys(read))

    def evaluate(self, event, night):
        cache = {}

        def fact_of(name):
            if name not in cache:
                cache[name] = compute_fact(name, event, night)
            return cache[name]

        matched = []
        for rule in self.rules:
            if holds(rule["when"], fact_of):
                matched.append(rule)
                if rule["stop"]:
                    break
        decision, reasons = combine(matched, self.default)
        return decision, reasons, matched, {f: fact_of(f) for f in self.reported}
