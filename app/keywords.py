"""The keyword table (Rule Language section 2) as data, and how each fact is computed."""

from dataclasses import dataclass
from datetime import date

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
MONEY_OUT = frozenset(OUT)
MONEY_IN = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})

ACCOUNT = "account_id"
CUSTOMER = "customer.id"
CARD = "card_id"
DEVICE = "device_id"
PAYEE = "counterparty.account_id"

EVENT_FIELDS = frozenset(
    "event." + f
    for f in [
        "type",
        "amount",
        "account_id",
        "customer.id",
        "customer.segment",
        "customer.age_band",
        "customer.account_age_days",
        "customer.last_active_days",
        "customer.avg_monthly_out",
        "customer.home_geo",
        "geo",
        "device_id",
        "rail",
        "memo",
        "counterparty.account_id",
        "counterparty.bank",
        "counterparty.name",
        "counterparty.first_seen",
        "agent_id",
        "card_id",
        "merchant.id",
        "merchant.category",
        "merchant.country",
        "entry_mode",
        "biller_category",
        "source",
        "source_country",
        "success",
        "old_device_id",
        "new_device_id",
        "method",
        "beneficiary.account_id",
        "beneficiary.bank",
        "beneficiary.name",
        "ref_seq",
        "verdict",
    ]
)

BUILTINS = frozenset(
    {
        "account.balance",
        "txn.hour",
        "txn.geo_is_home",
        "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new",
        "counterparty.first_seen_days",
        "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    }
)


def get(event, path):
    """Value at a dotted path, or None when it is absent or null."""
    for part in path.split("."):
        if not isinstance(event, dict):
            return None
        event = event.get(part)
    return event


@dataclass(frozen=True)
class Feature:
    agg: str  # count, sum, max, distinct, minutes_since, last
    types: tuple
    key: str
    window: int | None = None  # minutes; None means the whole night
    field: str | None = None
    where: str | None = None  # a name in FILTERS
    current: bool = False  # the current event counts too


FILTERS = {
    "failed": lambda e: e.get("success") is False,
    "succeeded": lambda e: e.get("success") is True,
    "big": lambda e: e.get("amount") is not None and e["amount"] >= 10000,
    "small": lambda e: e.get("amount") is not None and e["amount"] <= 100,
    "new_payee": lambda e: get(e, "counterparty.first_seen") is None,
}

T, M, C, L = ("TRANSFER",), ("MFS_CASHOUT",), ("CARD_TXN",), ("LOGIN",)

FEATURES = {
    "f.agents_90m": Feature("distinct", M, ACCOUNT, 90, "agent_id", current=True),
    "f.bills_20m": Feature("count", ("BILL_PAY",), ACCOUNT, 20),
    "f.card_30m": Feature("count", C, CARD, 30),
    "f.card_cnt_5m": Feature("count", C, CARD, 5),
    "f.card_count_10m": Feature("count", C, CARD, 10),
    "f.card_txn_15m": Feature("count", C, CARD, 15),
    "f.card_max_120m": Feature("max", C, CARD, 120, "amount", current=True),
    "f.card_max_30m": Feature("max", C, CARD, 30, "amount"),
    "f.small_card_10m": Feature("count", C, CARD, 10, where="small"),
    "f.cash_count_60m": Feature("count", M, CUSTOMER, 60),
    "f.cash_max_45m": Feature("max", M, ACCOUNT, 45, "amount"),
    "f.cashouts_10m": Feature("count", M, ACCOUNT, 10),
    "f.cp_senders_30m": Feature("distinct", T, PAYEE, 30, "account_id", current=True),
    "f.senders_15m": Feature("distinct", T, PAYEE, 15, "account_id", current=True),
    "f.senders_to_cp_60m": Feature("distinct", T, PAYEE, 60, "account_id", current=True),
    "f.payers_60m": Feature("distinct", T, PAYEE, 60, "account_id"),
    "f.cust_amt_60m": Feature("sum", ("TRANSFER", "LOGIN"), CUSTOMER, 60, "amount"),
    "f.dev_big_60m": Feature("count", ("TRANSFER", "MFS_CASHOUT"), DEVICE, 60, where="big"),
    "f.dev_fail_30m": Feature("count", L, DEVICE, 30, where="failed"),
    "f.dev_people_60m": Feature("distinct", ("LOGIN", "TRANSFER"), DEVICE, 60, "customer.id"),
    "f.devices_60m": Feature("distinct", L, CUSTOMER, 60, "device_id"),
    "f.failed_25m": Feature("count", L, CUSTOMER, 25, where="failed"),
    "f.last_memo": Feature("last", T, ACCOUNT, field="memo"),
    "f.last_out_memo": Feature("last", ("TRANSFER", "MFS_CASHOUT"), ACCOUNT, field="memo"),
    "f.last_reset_method": Feature("last", ("PASSWORD_RESET",), CUSTOMER, field="method"),
    "f.new_device": Feature("last", ("DEVICE_CHANGE",), CUSTOMER, field="new_device_id"),
    "f.mins_since_device_change": Feature("minutes_since", ("DEVICE_CHANGE",), CUSTOMER),
    "f.mins_since_fail": Feature("minutes_since", L, CUSTOMER, where="failed"),
    "f.mins_since_login": Feature("minutes_since", L, CUSTOMER, where="succeeded"),
    "f.mins_since_out": Feature("minutes_since", OUT, ACCOUNT),
    "f.mins_since_reset": Feature("minutes_since", ("PASSWORD_RESET",), CUSTOMER),
    "f.mins_since_sim_swap": Feature("minutes_since", ("SIM_SWAP",), CUSTOMER),
    "f.out_cnt_60m": Feature("count", OUT, ACCOUNT, 60),
    "f.out_new_sum_90m": Feature("sum", T, ACCOUNT, 90, "amount", where="new_payee"),
    "f.out_sum_30m_inc": Feature("sum", OUT, ACCOUNT, 30, "amount", current=True),
    "f.tr_max_60m": Feature("max", T, ACCOUNT, 60, "amount"),
}
for n in (20, 30, 45, 60):
    FEATURES[f"f.failed_logins_{n}m"] = Feature("count", L, CUSTOMER, n, where="failed")
for n in (10, 15, 20, 25, 30):
    FEATURES[f"f.out_count_{n}m"] = Feature("count", OUT, ACCOUNT, n)
for n in (15, 30, 60, 90):
    FEATURES[f"f.out_sum_{n}m"] = Feature("sum", OUT, ACCOUNT, n, "amount")

REPORTED = BUILTINS | FEATURES.keys()  # facts echoed in a response
KEYWORDS = REPORTED | EVENT_FIELDS


def compute_feature(spec, event, t, history):
    """history: earlier processed events as (epoch seconds, event), oldest first."""
    key = get(event, spec.key)
    if key is None:
        return None
    where = FILTERS.get(spec.where)

    def qualifies(e):
        return e["type"] in spec.types and get(e, spec.key) == key and (where is None or where(e))

    rows = [(t, event)] if spec.current and qualifies(event) else []
    newest_only = spec.agg in ("minutes_since", "last")
    start = t - spec.window * 60 if spec.window is not None else None
    for when, past in reversed(history):
        if start is not None and when < start:
            break
        if qualifies(past):
            rows.append((when, past))
            if newest_only:
                break

    if spec.agg == "count":
        return len(rows)
    if spec.agg == "minutes_since":
        return (t - rows[0][0]) // 60 if rows else None
    if spec.agg == "last":
        return get(rows[0][1], spec.field) if rows else None
    values = [v for _, e in rows if (v := get(e, spec.field)) is not None]
    if spec.agg == "sum":
        return sum(values)
    if spec.agg == "max":
        return max(values, default=None)
    return len(set(values))  # distinct


def compute_fact(name, event, night):
    """Value of any keyword for a money-out event; None means missing."""
    if name in EVENT_FIELDS:
        return get(event, name.removeprefix("event."))
    if name in FEATURES:
        return compute_feature(FEATURES[name], event, night.epoch(event), night.history)
    if name not in BUILTINS:
        return None
    if name == "account.balance":
        return night.balances[event["account_id"]]
    if name == "txn.hour":
        return int(event["ts"][11:13])
    if name == "txn.geo_is_home":
        geo = event.get("geo")
        return None if geo is None else geo == event["customer"]["home_geo"]
    if name == "txn.amount_pct_of_monthly_avg":
        return event["amount"] * 100 // max(1, event["customer"]["avg_monthly_out"])

    if event["type"] != "TRANSFER":
        return None
    payee = event["counterparty"]["account_id"]
    first_seen = event["counterparty"].get("first_seen")
    if name == "counterparty.is_new":
        return first_seen is None
    if name == "counterparty.confirmed_fraud":
        return payee in night.fraud_payees
    if name == "counterparty.first_seen_days":
        if first_seen is None:
            return None
        return (date.fromisoformat(event["ts"][:10]) - date.fromisoformat(first_seen)).days
    # counterparty.mins_since_beneficiary_add
    customer = event["customer"]["id"]
    for when, past in reversed(night.history):
        if past["type"] == "BENEFICIARY_ADD" and past["customer"]["id"] == customer and past["beneficiary"]["account_id"] == payee:
            return (night.epoch(event) - when) // 60
    return None
