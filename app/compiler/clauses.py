"""Finds several comparisons inside one clause.

"A card that already made 3 or more payments in the 10 minutes before this one is now charged 5000 Taka
or more" has no connecting word between its two comparisons. When a clause holds more values than one
comparison can use, every split point is tried, and the reading that most of the valid splits agree on wins.
"""

import json
import re
from collections import Counter

from app.compiler.phrases import BOOLEAN, UNDEFINED, find_window, has, leaf
from app.keywords import FEATURES

VALUE = re.compile(
    r"\b[gl]te-?\d+|\b(?:no |not )?(?:more|less|fewer|greater|higher|lower) than (?:the number )?-?\d+|\bat (?:the )?(?:least|most) (?:the number )?-?\d+"
    r"|\b(?:containsany|oneof|noneof) list\d+|\bq\d+\b|\bismissing\b"
    r"|never (?:\w+ ){0,3}paid|for the first time|paid (?:\w+ ){0,3}before|\bnew payee\b|(?:home|usual) (?:city|place|district)|\bfraudster\b"
)
UNIT = re.compile(
    r"(?:[gl]te|than (?:the number )?|(?:least|most) (?:the number )?)-?\d+ (taka|minutes?|days?|percent|times|different|outgoing|failed|earlier|payments?|transfers?)"
)


def unit_of(fact):
    """What a number compared with this fact counts."""
    if fact in FEATURES:
        agg = FEATURES[fact].agg
        return {"minutes_since": "minute", "sum": "taka", "max": "taka"}.get(agg, "count")
    if fact.endswith("mins_since_beneficiary_add"):
        return "minute"
    if fact.endswith("_days"):
        return "day"
    if fact == "txn.amount_pct_of_monthly_avg":
        return "percent"
    return "taka" if fact in ("event.amount", "account.balance", "event.customer.avg_monthly_out") else None


def fits(found, text):
    """Is this a comparison with something defined, in the unit that the text names?"""
    if not found or found.get("fact") in (None, UNDEFINED):
        return False
    if found["op"] not in ("gt", "gte", "lt", "lte"):
        return True
    said = UNIT.search(find_window(text)[1])
    if not said:
        return True
    unit = said[1].rstrip("s")
    return unit_of(found["fact"]) == (unit if unit in ("taka", "minute", "day", "percent") else "count")


def values_used(found):
    """How many of the values in the text belong to this one comparison."""
    feature = FEATURES.get(found.get("fact"))
    return 2 if feature and feature.where in ("small", "big", "new_payee") else 1


def split(text, quoted, lists, previous):
    """Return the comparisons of a clause that holds more than one, or None."""
    if len(text) > 600 or (has(text, r"\bwhether\b") and has(text, r"\bismissing\b")) or (has(text, r"\bpayees\b") and find_window(text)[0] is None):
        return None
    spans = [(m.start(), m.end()) for m in VALUE.finditer(text)]
    if not 2 <= len(spans) <= 4:
        return None

    def whole(part, before=previous):
        found = leaf(part, quoted, lists, before)
        return found if fits(found, part) and len(VALUE.findall(part)) <= values_used(found) else None

    if whole(text):
        return None
    votes = Counter()
    readings = {}
    for cut in (m.start() for m in re.finditer(r" (?=\S)", text)):
        if not spans[0][0] < cut < spans[-1][1] or any(a < cut < b for a, b in spans):
            continue
        left, right = text[:cut], text[cut:]
        if not VALUE.search(left) or not VALUE.search(right):
            continue
        first = whole(left)
        if not first:
            continue
        last = whole(right, first.get("fact", previous))
        rest = [last] if last else split(right, quoted, lists, previous)
        if not rest or any(first.get("fact") == r.get("fact") and first.get("fact") in BOOLEAN for r in rest):
            continue
        key = json.dumps([first, *rest], sort_keys=True)
        votes[key] += 1
        readings[key] = [first, *rest]
    return readings[votes.most_common(1)[0][0]] if votes else None
