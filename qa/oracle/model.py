"""Independent structured-rule reference model for a valid, sequenced event prefix."""

from collections import Counter
from operator import ge, gt, le, lt
from unicodedata import normalize

from qa.oracle.features import BUILTINS, FEATURES, MONEY, MONEY_IN, fact, timestamp

NUMERIC = {"gt": gt, "gte": ge, "lt": lt, "lte": le}


def equal(left, right):
    return type(left) is type(right) and left == right


def fold(text):
    return normalize("NFC", text).lower()


def matches(condition, facts):
    for group, reducer in (("all", all), ("any", any)):
        if group in condition:
            return reducer(matches(child, facts) for child in condition[group])
    if "not" in condition:
        return not matches(condition["not"], facts)
    value, target, op = facts[condition["fact"]], condition.get("value"), condition["op"]
    if op == "is_missing":
        return value is None
    if value is None:
        return False
    if op in NUMERIC:
        return type(value) is int and type(target) is int and NUMERIC[op](value, target)
    if op == "eq":
        return equal(value, target)
    if op == "neq":
        return type(value) is type(target) and value != target
    if op in ("in", "not_in"):
        found = any(equal(value, element) for element in target)
        return found if op == "in" else not found
    if op == "contains_any":
        return isinstance(value, str) and any(fold(part) in fold(value) for part in target)
    raise ValueError(op)


def reads(condition):
    if "fact" in condition:
        yield condition["fact"]
    elif "not" in condition:
        yield from reads(condition["not"])
    else:
        for child in condition.get("all", condition.get("any", [])):
            yield from reads(child)


def body(decision="ACK", reason="NONE"):
    return {"decision": decision, "reason_codes": [reason], "matched_rules": [], "actions": []}


class Night:
    def __init__(self):
        self.events = []
        self.index = {}
        self.reservations = {}
        self.frozen = set()
        self.fraud = set()
        self.hourly = Counter()

    def accept(self, event, rules=None, compilation_fails=False):
        kind = event["type"]
        result = body()
        if kind == "SESSION_START":
            self.available = {a["account_id"]: a["balance"] for a in event["config"]["accounts"]}
            self.capacity = event["config"]["hold_capacity_per_hour"]
            self.rules = rules if not compilation_fails else {**rules, "rules": []}
        elif kind == "RULES_UPDATE" and not compilation_fails:
            self.rules = rules
        elif kind == "ANALYST_VERDICT":
            self.verdict(event)
        elif kind in MONEY:
            result = self.money(event)
        self.events.append(event)
        self.index[event["seq"]] = event
        if compilation_fails:
            return {"status": 422, "body": {"error": "COMPILATION_FAILED"}}
        return {"status": 200, "body": result}

    def verdict(self, event):
        target = self.index.get(event["ref_seq"])
        if target is None:
            return
        fraud = event["verdict"] == "FRAUD"
        if fraud and target["type"] == "TRANSFER":
            self.fraud.add(target["counterparty"]["account_id"])
        if self.reservations.pop(target["seq"], None) is not None:
            if fraud:
                self.available[target["account_id"]] += target["amount"]
            elif target.get("rail") == "INTERNAL":
                self.available[target["counterparty"]["account_id"]] += target["amount"]

    def rule_result(self, event):
        enabled = sorted((r for r in self.rules["rules"] if r["enabled"]), key=lambda r: (r["priority"], r["id"]))
        facts = {
            name: fact(name, event, self.events, self.available[event["account_id"]], self.fraud) for rule in enabled for name in reads(rule["when"])
        }
        matched = []
        for rule in enabled:
            if matches(rule["when"], facts):
                matched.append(rule)
                if rule["stop"]:
                    break
        # Organizer clarification: DECLINE > HOLD > APPROVE, and only rules with the winning decision give reasons.
        outcomes = matched or [self.rules["default"]]
        decision = next(d for d in ("DECLINE", "HOLD", "APPROVE") if any(r["decision"] == d for r in outcomes))
        reasons = list(dict.fromkeys(r["reason"] for r in outcomes if r["decision"] == decision))
        result = body(decision)
        result["reason_codes"] = [r for r in reasons if r != "NONE"] or ["NONE"]
        result["matched_rules"] = [r["id"] for r in matched]
        result["facts"] = {k: v for k, v in facts.items() if k in BUILTINS or k[2:] in FEATURES and k.startswith("f.")}
        return result, any(r["freeze"] and r["decision"] == "DECLINE" for r in matched)

    def money(self, event):
        source, amount = event["account_id"], event["amount"]
        if event["type"] in MONEY_IN:
            self.available[source] += amount
            return body("APPROVE") | {"balance_after": self.available[source]}
        if source in self.frozen:
            return body("DECLINE", "ACCOUNT_FROZEN") | {"balance_after": self.available[source]}
        if amount > self.available[source]:
            return body("DECLINE", "INSUFFICIENT_FUNDS") | {"balance_after": self.available[source]}
        result, freeze = self.rule_result(event)
        hour = timestamp(event).replace(minute=0, second=0)
        decision = result["decision"]
        if decision == "HOLD":
            if self.hourly[hour] >= self.capacity:
                decision = result["decision"] = "APPROVE"
                result["reason_codes"] = ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.hourly[hour] += 1
                self.reservations[event["seq"]] = amount
        if decision == "DECLINE" and freeze:
            self.frozen.add(source)
            result["actions"] = [{"type": "FREEZE", "account_id": source}]
        if decision in ("HOLD", "APPROVE"):
            self.available[source] -= amount
        if decision == "APPROVE" and event.get("rail") == "INTERNAL":
            self.available[event["counterparty"]["account_id"]] += amount
        return result | {"balance_after": self.available[source]}
