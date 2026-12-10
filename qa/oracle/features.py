"""Straight scans of the accepted prefix. Definitions transcribed from RL §2."""

from datetime import date, datetime

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
MONEY_IN = ("SALARY_CREDIT", "REMITTANCE_IN")
MONEY = OUT + MONEY_IN
TR, CASH, CARD, LOGIN = ("TRANSFER",), ("MFS_CASHOUT",), ("CARD_TXN",), ("LOGIN",)
A, C, D, P, K = "account_id", "customer.id", "device_id", "counterparty.account_id", "card_id"

# PS §7.3 and RL §2. An unlisted field in an otherwise valid delivery is ignored.
EVENT_PATHS = {
    "TRANSFER": "rail device_id geo memo counterparty.account_id counterparty.bank counterparty.name counterparty.first_seen",
    "MFS_CASHOUT": "agent_id geo memo",
    "CARD_TXN": "card_id entry_mode merchant.id merchant.category merchant.country",
    "BILL_PAY": "biller_category",
    "SALARY_CREDIT": "source",
    "REMITTANCE_IN": "source_country",
    "LOGIN": "device_id geo success",
    "DEVICE_CHANGE": "old_device_id new_device_id",
    "SIM_SWAP": "",
    "PASSWORD_RESET": "device_id method",
    "BENEFICIARY_ADD": "beneficiary.account_id beneficiary.bank beneficiary.name",
    "ANALYST_VERDICT": "ref_seq verdict",
}
CUSTOMER_PATHS = {
    "customer." + name
    for name in (
        "id",
        "segment",
        "age_band",
        "account_age_days",
        "last_active_days",
        "avg_monthly_out",
        "home_geo",
    )
}
FIELDS_BY_TYPE = {}
for kind, paths in EVENT_PATHS.items():
    fields = set(paths.split()) | {"type"}
    if kind != "ANALYST_VERDICT":
        fields |= CUSTOMER_PATHS
    if kind in MONEY:
        fields |= {"amount", "account_id"}
    FIELDS_BY_TYPE[kind] = fields


def path(event, field):
    if field not in FIELDS_BY_TYPE.get(event["type"], {"type"}):
        return None
    for part in field.split("."):
        if not isinstance(event, dict):
            return None
        event = event.get(part)
    return event


def timestamp(event):
    return datetime.fromisoformat(event["ts"])


def fail(e):
    return e["success"] is False


def success(e):
    return e["success"] is True


# key, allowed event types, minutes, aggregate, aggregate field, include current, filter
FEATURES = {
    "agents_90m": (A, CASH, 90, "distinct", "agent_id", True),
    "bills_20m": (A, ("BILL_PAY",), 20),
    "card_cnt_5m": (K, CARD, 5),
    "card_count_10m": (K, CARD, 10),
    "card_txn_15m": (K, CARD, 15),
    "card_30m": (K, CARD, 30),
    "card_max_120m": (K, CARD, 120, "max", "amount", True),
    "card_max_30m": (K, CARD, 30, "max", "amount"),
    "cash_count_60m": (C, CASH, 60),
    "cash_max_45m": (A, CASH, 45, "max", "amount"),
    "cashouts_10m": (A, CASH, 10),
    "cp_senders_30m": (P, TR, 30, "distinct", A, True),
    "cust_amt_60m": (C, TR + LOGIN, 60, "sum", "amount"),
    "dev_big_60m": (D, TR + CASH, 60, "count", None, False, lambda e: e["amount"] >= 10000),
    "dev_fail_30m": (D, LOGIN, 30, "count", None, False, fail),
    "dev_people_60m": (D, LOGIN + TR, 60, "distinct", C),
    "devices_60m": (C, LOGIN, 60, "distinct", D),
    "failed_25m": (C, LOGIN, 25, "count", None, False, fail),
    "last_memo": (A, TR, None, "latest", "memo"),
    "last_out_memo": (A, TR + CASH, None, "latest", "memo"),
    "last_reset_method": (C, ("PASSWORD_RESET",), None, "latest", "method"),
    "mins_since_device_change": (C, ("DEVICE_CHANGE",), None, "since"),
    "mins_since_fail": (C, LOGIN, None, "since", None, False, fail),
    "mins_since_login": (C, LOGIN, None, "since", None, False, success),
    "mins_since_out": (A, OUT, None, "since"),
    "mins_since_reset": (C, ("PASSWORD_RESET",), None, "since"),
    "mins_since_sim_swap": (C, ("SIM_SWAP",), None, "since"),
    "new_device": (C, ("DEVICE_CHANGE",), None, "latest", "new_device_id"),
    "out_cnt_60m": (A, OUT, 60),
    "out_new_sum_90m": (A, TR, 90, "sum", "amount", False, lambda e: path(e, "counterparty.first_seen") is None),
    "out_sum_30m_inc": (A, OUT, 30, "sum", "amount", True),
    "payers_60m": (P, TR, 60, "distinct", A),
    "senders_15m": (P, TR, 15, "distinct", A, True),
    "senders_to_cp_60m": (P, TR, 60, "distinct", A, True),
    "small_card_10m": (K, CARD, 10, "count", None, False, lambda e: e["amount"] <= 100),
    "tr_max_60m": (A, TR, 60, "max", "amount"),
}
for window in (20, 30, 45, 60):
    FEATURES[f"failed_logins_{window}m"] = (C, LOGIN, window, "count", None, False, fail)
for window in (10, 15, 20, 25, 30):
    FEATURES[f"out_count_{window}m"] = (A, OUT, window)
for window in (15, 30, 60, 90):
    FEATURES[f"out_sum_{window}m"] = (A, OUT, window, "sum", "amount")


def aggregate(event, history, key, kinds, window, mode="count", field=None, include=False, predicate=lambda e: True):
    match_key = path(event, key)
    if match_key is None:
        return None
    now = timestamp(event)
    candidates = [*history, event] if include else history
    matches = [
        e
        for e in candidates
        if e["type"] in kinds
        and path(e, key) == match_key
        and predicate(e)
        and (window is None or 0 <= (now - timestamp(e)).total_seconds() <= window * 60)
    ]
    if mode == "count":
        return len(matches)
    if mode == "since":
        return int((now - timestamp(matches[-1])).total_seconds() // 60) if matches else None
    if mode == "latest":
        return path(matches[-1], field) if matches else None
    values = [path(e, field) for e in matches if path(e, field) is not None]
    if mode == "sum":
        return sum(values)
    if mode == "max":
        return max(values, default=None)
    return len({(type(value), value) for value in values})


BUILTINS = {
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}


def fact(name, event, history, balance, fraud):
    if name.startswith("event."):
        return path(event, name[6:])
    if name.startswith("f.") and name[2:] in FEATURES:
        return aggregate(event, history, *FEATURES[name[2:]])
    if name == "account.balance":
        return balance
    if name == "txn.hour":
        return timestamp(event).hour
    if name == "txn.geo_is_home":
        geo = path(event, "geo")
        return None if geo is None else geo == event["customer"]["home_geo"]
    if name == "txn.amount_pct_of_monthly_avg":
        return event["amount"] * 100 // max(1, event["customer"]["avg_monthly_out"])
    if event["type"] != "TRANSFER":
        return None
    payee = event["counterparty"]
    first = payee["first_seen"]
    if name == "counterparty.is_new":
        return first is None
    if name == "counterparty.first_seen_days" and first is not None:
        return (timestamp(event).date() - date.fromisoformat(first)).days
    if name == "counterparty.confirmed_fraud":
        return payee["account_id"] in fraud
    if name == "counterparty.mins_since_beneficiary_add":
        return aggregate(
            event, history, C, ("BENEFICIARY_ADD",), None, "since", predicate=lambda e: e["beneficiary"]["account_id"] == payee["account_id"]
        )
    return None
