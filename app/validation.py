"""Request validation (Problem Statement sections 7 and 8.4)."""

import json
import re
from datetime import date, datetime


class ApiError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def missing():
    return ApiError(400, "MISSING_FIELD")


def invalid():
    return ApiError(400, "INVALID_FIELD")


TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+06:00", re.ASCII)
DAY = re.compile(r"\d{4}-\d\d-\d\d", re.ASCII)


def integer(minimum=None):
    def check(v):
        return isinstance(v, int) and not isinstance(v, bool) and (minimum is None or v >= minimum)

    return check


def string(v):
    return isinstance(v, str)


def name(v):
    return isinstance(v, str) and v != ""


def boolean(v):
    return isinstance(v, bool)


def one_of(*values):
    return lambda v: isinstance(v, str) and v in values


def _parses(v, pattern, parser):
    if not isinstance(v, str) or not pattern.fullmatch(v):
        return False
    try:
        parser(v)
        return True
    except ValueError:
        return False


def timestamp(v):
    return _parses(v, TS, lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))


def day(v):
    return _parses(v, DAY, date.fromisoformat)


class Nullable:
    def __init__(self, check, key_required):
        self.check, self.key_required = check, key_required


CUSTOMER = {
    "id": name,
    "segment": one_of("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
    "age_band": one_of("18-25", "26-35", "36-45", "46-59", "60+"),
    "account_age_days": integer(0),
    "last_active_days": integer(0),
    "avg_monthly_out": integer(0),
    "home_geo": string,
}
RULES = {
    "version": string,
    "default": {"decision": one_of("APPROVE", "HOLD", "DECLINE"), "reason": string},
    "rules": [{"id": string, "priority": integer(), "enabled": boolean, "text": string}],
}
MONEY = {"customer": CUSTOMER, "account_id": name, "amount": integer(1)}
MEMO = Nullable(string, key_required=False)

ENVELOPE = {"session_id": name, "seq": integer(1), "type": string, "ts": timestamp, "received_at": timestamp}
TYPES = {
    "SESSION_START": {
        "config": {
            "night_start": timestamp,
            "night_end": timestamp,
            "hold_capacity_per_hour": integer(0),
            "gap_timeout_ms": integer(0),
            "accounts": [{"account_id": name, "customer_id": name, "balance": integer()}],
            "rules": RULES,
        }
    },
    "RULES_UPDATE": {"rules": RULES},
    "SESSION_END": {},
    "SIM_SWAP": {"customer": CUSTOMER},
    "LOGIN": {"customer": CUSTOMER, "device_id": name, "geo": string, "success": boolean},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": name, "new_device_id": name},
    "PASSWORD_RESET": {"customer": CUSTOMER, "device_id": name, "method": string},
    "BENEFICIARY_ADD": {"customer": CUSTOMER, "beneficiary": {"account_id": name, "bank": string, "name": string}},
    "ANALYST_VERDICT": {"ref_seq": integer(1), "verdict": one_of("FRAUD", "LEGIT")},
    "SALARY_CREDIT": MONEY | {"source": string},
    "REMITTANCE_IN": MONEY | {"source_country": string},
    "BILL_PAY": MONEY | {"biller_category": string},
    "MFS_CASHOUT": MONEY | {"agent_id": name, "geo": string, "memo": MEMO},
    "CARD_TXN": MONEY
    | {
        "card_id": name,
        "merchant": {"id": name, "category": string, "country": string},
        "entry_mode": one_of("ONLINE", "POS"),
    },
    "TRANSFER": MONEY
    | {
        "rail": one_of("NPSB", "BEFTN", "RTGS", "INTERNAL"),
        "device_id": name,
        "geo": string,
        "counterparty": {
            "account_id": name,
            "bank": string,
            "name": string,
            "first_seen": Nullable(day, key_required=True),
        },
        "memo": MEMO,
    },
}


def clean(value, schema):
    """Check value against schema and return it without unlisted fields."""
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            raise invalid()
        out = {}
        for key, sub in schema.items():
            if isinstance(sub, Nullable):
                if key not in value and sub.key_required:
                    raise missing()
                if value.get(key) is None:
                    out[key] = None
                    continue
                sub = sub.check
            elif value.get(key) is None:
                raise missing()
            out[key] = clean(value[key], sub)
        return out
    if isinstance(schema, list):
        if not isinstance(value, list):
            raise invalid()
        return [clean(v, schema[0]) for v in value]
    if not schema(value):
        raise invalid()
    return value


def _no_constant(_):
    raise ValueError("NaN and Infinity are not JSON")


def parse(body):
    try:
        data = json.loads(body.decode("utf-8"), parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise ApiError(400, "MALFORMED_JSON") from None
    if not isinstance(data, dict):
        raise ApiError(400, "MALFORMED_JSON")
    return data


def validate(data, find_night):
    """Return (clean event, night). The night is None only for a new SESSION_START."""
    envelope = clean(data, ENVELOPE)
    kind = envelope["type"]
    if kind not in TYPES:
        raise ApiError(400, "UNKNOWN_TYPE")
    night = find_night(envelope["session_id"])
    if night is None and kind != "SESSION_START":
        raise ApiError(400, "UNKNOWN_SESSION")
    if kind == "SESSION_START" and envelope["seq"] != 1:
        raise invalid()
    event = envelope | clean(data, TYPES[kind])
    if "account_id" in event and event["account_id"] not in night.balances:
        raise ApiError(400, "UNKNOWN_ACCOUNT")
    if event.get("rail") == "INTERNAL" and event["counterparty"]["account_id"] not in night.balances:
        raise ApiError(400, "UNKNOWN_ACCOUNT")
    return event, night
