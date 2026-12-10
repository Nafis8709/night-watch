"""Render explicitly authored ASTs in the desk's English conventions."""

from json import dumps

NAMES = {
    "event.amount": "the amount",
    "event.rail": "the transfer rail",
    "event.memo": "the memo",
    "event.customer.segment": "the customer's segment",
    "event.customer.age_band": "the customer's age band",
    "event.biller_category": "the biller category",
    "event.entry_mode": "the card entry mode",
    "event.merchant.category": "the merchant category",
    "event.merchant.country": "the merchant's country",
    "event.counterparty.name": "the payee's name",
    "event.counterparty.bank": "the payee's bank",
    "event.device_id": "the device used",
    "account.balance": "the available balance just before this payment",
    "txn.hour": "the Dhaka clock hour when the payment happened",
    "txn.geo_is_home": "whether the payment was made in the customer's usual city",
    "txn.amount_pct_of_monthly_avg": "the amount as a percentage of the customer's average monthly outgoing amount",
    "counterparty.is_new": "whether the payee is new",
    "counterparty.first_seen_days": "the number of calendar days since the customer first paid this payee",
    "counterparty.confirmed_fraud": "whether the payee is a confirmed fraudster",
    "counterparty.mins_since_beneficiary_add": "the minutes since this customer last added this payee as a beneficiary",
    "unknown.risk": "the customer's risk score",
}

REASONS = {
    "NONE": "with no fraud reason",
    "ACCOUNT_TAKEOVER": "as an account takeover",
    "MULE_ACTIVITY": "as mule activity",
    "SOCIAL_ENGINEERING_SCAM": "as a social engineering scam",
    "CARD_TESTING": "as card testing",
    "DORMANT_REACTIVATION": "as a dormant reactivation",
}


def leaf(fact, op, value=None):
    return {"fact": fact, "op": op, "value": value}


def condition(node):
    if "not" in node:
        return "it is not the case that " + condition(node["not"])
    for kind, leading, joiner, empty in (
        ("all", "all of these: ", "; ", "all of an empty list of conditions are met, which is always true"),
        ("any", "any one of these: ", "; ", "any one of an empty list of conditions is met, which is never true"),
    ):
        if kind in node:
            children = node[kind]
            if not children:
                return empty
            if len(children) == 2:
                first, last = map(condition, children)
                if kind == "all":
                    return f"both {first} and {last}"
                return f"either {first} or {last}"
            return leading + joiner.join(map(condition, children))
    name = node.get("phrase") or NAMES[node["fact"]]
    op, value = node["op"], node.get("value")
    if op == "is_missing":
        return name + " is missing or null"
    if op in ("in", "not_in", "contains_any"):
        phrasing = {"in": "is one of", "not_in": "is none of", "contains_any": "contains any of these, ignoring case:"}
        if not value:
            if op == "contains_any":
                return name + " contains any of an empty list of strings, which is never true"
            truth = "always true" if op == "not_in" else "never true"
            return f"{name} {phrasing[op]} an empty list of values, which is {truth}"
        return f"{name} {phrasing[op]} " + ", ".join(dumps(v, ensure_ascii=False) for v in value)
    verbs = {
        "eq": "is equal to",
        "neq": "is not equal to",
        "gt": "is more than",
        "gte": "is at least",
        "lt": "is less than",
        "lte": "is no more than",
    }
    literal = node.get("literal", dumps(value, ensure_ascii=False))
    return f"{name} {verbs[op]} {literal}"


def rule(
    when, *, id="R", priority=10, enabled=True, decision="HOLD", reason="MULE_ACTIVITY", freeze=False, stop=True, outcome_first=False, text=None
):
    outcome = decision.lower() + " it " + REASONS[reason]
    if freeze:
        outcome += " and freeze the account"
    continuation = "don't check any further rules" if stop else "keep checking the rest"
    if text is None:
        sentence = condition(when)
        if outcome_first:
            text = f"{outcome.capitalize()} when {sentence}. Once that matches, {continuation}."
        else:
            text = f"If {sentence}, then {outcome}, and {continuation}."
    return {
        "id": id,
        "priority": priority,
        "enabled": enabled,
        "decision": decision,
        "reason": reason,
        "freeze": freeze,
        "stop": stop,
        "when": when,
        "text": text,
    }


def ruleset(*rules, default="APPROVE", reason="NONE", version="R1"):
    return {"version": version, "default": {"decision": default, "reason": reason}, "rules": list(rules)}


def wire(rules):
    return rules | {"rules": [{key: rule[key] for key in ("id", "priority", "enabled", "text")} for rule in rules["rules"]]}
