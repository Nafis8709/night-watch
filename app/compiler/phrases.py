"""Links one spoken comparison ("the amount is at least 50000 Taka") to a keyword, operator and value.

The text has been normalised by parser.py: lower case, contractions expanded, quoted strings replaced
by `qN`, value lists by `listN`, and groups of event types by `types_...` words.
"""

import re

from app.keywords import FEATURES

UNDEFINED = "UNDEFINED"  # something the keyword table does not define: always missing


def has(text, *patterns):
    return any(re.search(p, text) for p in patterns)


# ---- event types ---------------------------------------------------------

TYPE_WORDS = [
    (
        "CARD_TXN",
        r"card (?:payment|transaction|purchase|charge)s?|payments? (?:made )?(?:with|by|on) (?:the |a |this |that )?(?:same )?card",
    ),
    ("BILL_PAY", r"bill payments?|bills? paid"),
    ("MFS_CASHOUT", r"(?:mfs |mobile financial services? |mobile )?cash[- ]?outs?"),
    ("BENEFICIARY_ADD", r"beneficiary adds?"),
    ("DEVICE_CHANGE", r"device changes?"),
    ("SIM_SWAP", r"sim swaps?"),
    ("PASSWORD_RESET", r"password resets?"),
    ("SALARY_CREDIT", r"salary credits?"),
    ("REMITTANCE_IN", r"incoming remittances?"),
    ("ANALYST_VERDICT", r"analyst verdicts?"),
    ("LOGIN", r"(?:login attempts?|log[- ]?ins?|sign[- ]?ins?)"),
    ("TRANSFER", r"(?:money |bank )?transfers?"),
]
ANY_TYPE = "|".join(p for _, p in TYPE_WORDS)


def type_of(phrase):
    for name, pattern in TYPE_WORDS:
        if re.fullmatch(pattern, phrase.strip()):
            return name
    return None


def types_in(text):
    found = set()
    for group in re.findall(r"types((?:_[a-z]+)+)", text):
        found |= {TYPE_CODES[c] for c in group[1:].split("_")}
    rest = re.sub(r"types(?:_[a-z]+)+", " ", text)
    for name, pattern in TYPE_WORDS:
        if re.search(rf"\b(?:{pattern})\b", rest):
            found.add(name)
            rest = re.sub(rf"\b(?:{pattern})\b", " ", rest)
    if has(rest, r"\b(?:log(?:ged|ging|s)?|sign(?:ed|ing|s)?) ?(?:in|on)\b"):
        found.add("LOGIN")
    if has(rest, r"\btransferr(?:ed|ing)\b"):
        found.add("TRANSFER")
    if has(rest, r"\bcash(?:ed|ing)? out\b|\b(?:withdr[ae]w\w*|t[ao]ken?|took|taking) (?:out )?cash\b|\bcash (?:taken out|withdrawals?|withdrawn)\b"):
        found.add("MFS_CASHOUT")
    return found


TYPE_CODES = {name.lower().replace("_", ""): name for name, _ in TYPE_WORDS}
OUT = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}

# ---- published enum values in plain words ----------------------------------

ENUMS = {
    "event.customer.segment": [
        (
            "EXPAT_FAMILY",
            r"expat(?:riate)?[ _-]?famil(?:y|ies)|famil(?:y|ies) of (?:an )?expat\w*",
        ),
        ("STUDENT", r"students?"),
        ("SALARIED", r"salaried"),
        ("BUSINESS", r"business"),
        ("ELDERLY", r"elderly"),
        ("GENERAL", r"general"),
    ],
    "event.customer.age_band": [
        (
            "60+",
            r"60\+|(?:aged? )?60 (?:years )?(?:or|and) (?:more|older|over)|gte60|at least 60",
        ),
        ("18-25", r"18 ?(?:-|to|through) ?25"),
        ("26-35", r"26 ?(?:-|to|through) ?35"),
        ("36-45", r"36 ?(?:-|to|through) ?45"),
        ("46-59", r"46 ?(?:-|to|through) ?59"),
    ],
    "event.rail": [
        ("NPSB", r"npsb"),
        ("BEFTN", r"beftn"),
        ("RTGS", r"rtgs"),
        (
            "INTERNAL",
            r"internal(?:ly)?|(?:inside|within) (?:the|this|our) (?:same )?bank",
        ),
    ],
    "event.entry_mode": [
        ("ONLINE", r"online"),
        ("POS", r"pos\b|point[- ]of[- ]sale|in[- ]store|in person"),
    ],
    "event.verdict": [("FRAUD", r"fraud"), ("LEGIT", r"legit(?:imate)?")],
}

ANY_ENUM = "|".join(p for field, pairs in ENUMS.items() if field != "event.verdict" for _, p in pairs)


def enum_value(field, text):
    for value, pattern in ENUMS.get(field, []):
        if re.search(rf"(?<![\w-])(?:{pattern})(?![\w-])", text):
            return value
    if field == "event.type":
        kinds = types_in(text)
        if len(kinds) == 1:
            return kinds.pop()
    return None


# ---- operators -------------------------------------------------------------

UNIT = r"(?: (?:taka|minutes?|days?|times?|percent|%|hours?))?"
NUMBER = r"(-?\d+)"


def numeric_operator(text):
    """Return (op, value, text without the comparison) for the first boundary phrase of section 1.7."""
    found = None
    for op, pattern in (
        ("lte", r"\blte(-?\d+)\b"),
        ("gte", r"\bgte(-?\d+)\b"),
        (
            "lte",
            rf"\b(?:no|not) (?:more|greater|higher|larger|later) than (?:the number )?{NUMBER}",
        ),
        (
            "gte",
            rf"\b(?:no|not) (?:less|fewer|lower|smaller|earlier) than (?:the number )?{NUMBER}",
        ),
        ("lte", rf"\bat (?:the )?most (?:the number )?{NUMBER}"),
        ("gte", rf"\bat (?:the )?least (?:the number )?{NUMBER}"),
        (
            "gt",
            rf"\b(?:more|greater|higher|larger|bigger) than (?:the number )?{NUMBER}",
        ),
        ("gt", rf"\bexceed(?:s|ed|ing)? (?:the number )?{NUMBER}"),
        ("lt", rf"\b(?:less|fewer|lower|smaller) than (?:the number )?{NUMBER}"),
    ):
        m = re.search(pattern, text)
        if m and (found is None or m.start() < found[1].start()):
            found = op, m
    if found is None:
        return None
    op, m = found
    return op, int(m[1]), text[: m.start()] + " cmp " + text[m.end() :]


# ---- windows ---------------------------------------------------------------

WINDOW = re.compile(
    r"(?:(?:in|during|over|within|from|for|inside|across) )?(?:the )?(?:last|past|previous|preceding|prior|final)? ?"
    r"\b(\d+)[- ]?minutes?(?: window| period| stretch| span)?"
    r"(?= (?:before|leading|prior|up to|preceding|running up|ending|right before|just before|that (?:came|led|went|ended)|immediately))"
    r"|(?:last|past|previous|preceding|prior) (\d+)[- ]?minutes?\b"
    r"|\b(\d+)[- ]minute (?:window|period|stretch|span)"
)


def find_window(text):
    m = WINDOW.search(text)
    if not m:
        return None, text
    return int(m[1] or m[2] or m[3]), text[: m.start()] + " win " + text[m.end() :]


# ---- subjects --------------------------------------------------------------

FAILED = r"\bfail\w*|unsuccessful\w*|did not (?:work|succeed|go through)|was not successful|not work(?:ed)?\b|wrong password|log[- ]?ins? wrong|wrong log[- ]?ins?|incorrect\w*"
THIS_TOO = (
    r"\b(?:this|the current) (?:one|event|payment|transfer|transaction|cash[- ]?out|card payment) (?:together|along|combined|taken together) with\b|"
    r"(?:count|includ|with|plus|add|together)\w*[^,;]*\b(?:this|the current|the present) (?:one|event|payment|transfer|transaction|cash[- ]?out|card payment)"
    r"(?! (?:is |are )?(?:not|excluded))|this (?:one|event|payment|transfer|transaction|cash[- ]?out|card payment|current one)"
    r"(?: itself)?(?: is| are| being)? (?:included|counted|also counts|counts|too|as well)|\bthe current (?:one|event|payment|transfer|transaction|cash[- ]?out)"
    r"[^,;]*(?:includ|count|too)|includ\w* the current|count\w* the current"
)
NOT_THIS = (
    r"\bleav\w+ (?:this|the current) \w+(?: \w+)? out\b|"
    r"(?:not|without|excluding|never|leaving out|apart from)[^,;]*\b(?:this|the current) (?:one|event|payment|transfer|transaction|cash[- ]?out|card payment)"
    r"|(?:this|the current) (?:one|event|payment|transfer|transaction|cash[- ]?out|card payment)[^,;]*(?:not (?:counted|included|being|to be|part)|does not|excluded|left out)"
)


def counts_current(text):
    """True or False when the text says whether the current event counts, None when it does not say."""
    text = re.sub(
        r"\b(?:before|preceding|prior to|up to|to|until) (?:this|the current) (?:one|event|\w+)",
        " ",
        text,
    )
    if has(text, NOT_THIS):
        return False
    return True if has(text, THIS_TOO) else None


def includes_current(text):
    return counts_current(text) is True


# Scopes and filters that no feature of the table has (RL 1.6, item 5).
UNLISTED = (
    r"\b(?:same|this) (?:\w+ )?(?:merchant|shop|store|seller|agent|bank|city|place|district|location|country|category|biller|rail|memo)\b",
    r"\b(?:at|with|through|by|from) the (?:merchant|shop|store|seller|agent)\b",
    r"\b(?:online|pos|in[- ]store|npsb|rtgs|beftn|internal|declined|approved|rejected|refused|held) (?:earlier |previous )?(?:\w+ )?(?:payments|transfers|cash[- ]?outs)\b",
)


def history_subject(text, window):
    """The feature that the text describes, or UNDEFINED when the table has none with exactly those properties."""
    name = closest_feature(text, window)
    feature = FEATURES.get(name)
    if not feature:
        return name
    said = counts_current(text)
    if has(text, *UNLISTED) or (said is not None and said != feature.current):
        return UNDEFINED
    if feature.agg != "distinct" and has(text, r"\b(?:to|by|for) (?:the same|this) (?:payee|recipient|receiving account)\b"):
        return UNDEFINED
    return name


def same_key(text, field):
    """Which key a history phrase is about, or None when it does not say."""
    if has(text, r"\b(?:same|this|that|the) device\b|from the device|on the device"):
        if not has(
            text,
            r"different devices|distinct devices|customer (?:has )?(?:logged|used|signed)",
        ):
            return "device_id"
    if has(
        text,
        r"\b(?:(?:same|this|that|the|their|its|one) |\w+'s )(?:same |own |bank |debit |credit )?card\b(?! (?:payment|transaction|purchase|spend))",
    ):
        return "card_id"
    if has(
        text,
        r"\b(?:to|into|paid|sent|reached|by|for|of|with) (?:the |this |that )?(?:very )?(?:same )?(?:payee|recipient|receiving account|receiver)",
    ):
        return "counterparty.account_id"
    if has(
        text,
        r"\b(?:same|this|that|the) account\b|from the account|account has|account holder",
    ):
        return "account_id"
    if has(text, r"\bcustomer|\bthey\b|\btheir\b|\bperson\b"):
        return "customer.id"
    return None


def pick(agg, types, window, key=None, where=None, current=None):
    """The feature that fits, or UNDEFINED. Unsaid properties only break ties."""
    found = [(n, f) for n, f in FEATURES.items() if f.agg == agg and set(f.types) == types and f.window == window and f.where == where]
    if key == "device_id":  # a customer's count never stands in for a device's count
        found = [(n, f) for n, f in found if f.key == key]
    if key in ("customer.id", "account_id") and types == {"CARD_TXN"}:
        return UNDEFINED  # the table counts card payments per card only (RL 1.6, item 5)
    for attribute, wanted in (("key", key), ("current", current)):
        if len(found) > 1 and wanted is not None:
            found = [(n, f) for n, f in found if getattr(f, attribute) == wanted] or found
    return found[0][0] if found else UNDEFINED


def closest_feature(text, window):
    """A count, sum, maximum or distinct count over a window."""
    current = includes_current(text)
    types = types_in(text)
    if has(text, r"outgoing payments?|payments? out\b|paid out|sent out") and not types:
        types = set(OUT)
    failed = has(text, FAILED)
    if not types:
        if has(text, r"\bbills?\b"):
            types = {"BILL_PAY"}
        elif has(text, r"\bcard\b"):
            types = {"CARD_TXN"}
    distinct = has(text, r"\bdifferent\b|\bdistinct\b|\bunique\b|\bseparate\b")
    total = has(
        text,
        r"\btotal(?:s|led|ling)?\b|\bsum\b|add(?:s|ed|ing)? up|\bcombined\b|altogether|\bin all\b|\btogether\b|how much|\bcmp\s+taka\b",
    )
    biggest = has(text, r"\blargest\b|\bbiggest\b|\bhighest\b|\bmaximum\b|\bgreatest\b")

    if distinct and types == {"LOGIN", "TRANSFER"}:
        return pick("distinct", types, window)
    if distinct:
        if has(text, r"\bagents?\b"):
            return pick("distinct", {"MFS_CASHOUT"}, window)
        if has(text, r"(?:different|distinct|unique|separate) (?:login )?devices?"):
            return pick("distinct", {"LOGIN"}, window, "customer.id")
        if has(
            text,
            r"(?:different|distinct|unique|separate) (?:customers?|people|persons?|users?)",
        ) and has(text, r"\bdevice"):
            return pick("distinct", {"LOGIN", "TRANSFER"}, window)
        if has(
            text,
            r"(?:different|distinct|unique|separate) (?:\w+ )?(?:accounts?|senders?|payers?|customers?|people)",
        ):
            return pick("distinct", {"TRANSFER"}, window, current=current)
        return UNDEFINED
    if biggest:
        return pick("max", types, window, same_key(text, None), current=current)
    if total and not has(text, r"number of|how many|\bcount\b|times"):
        new = has(
            text,
            r"new payees?|never[- ](?:before[- ])?(?:been )?paid|first[- ]time payees?|not (?:\w+ )?paid before|no first|first seen|for the first time",
        )
        return pick(
            "sum",
            types,
            window,
            same_key(text, None),
            "new_payee" if new else None,
            current,
        )
    if failed:
        return pick("count", {"LOGIN"}, window, same_key(text, None) or "customer.id", "failed")
    where = None
    if types == {"TRANSFER", "MFS_CASHOUT"}:
        where = "big" if has(text, r"\b10000\b") else None
    elif types == {"CARD_TXN"} and has(text, r"\b(?:lte)?100\b"):
        where = "small"
    return pick("count", types, window, same_key(text, None), where, current)


def last_value_subject(text):
    """The latest memo, reset method or new device of the night."""
    earlier = has(
        text,
        r"\blatest\b|\blast\b|\bmost recent\w*\b|\bprevious\b|\bearlier\b|\bprior\b|\bnewest\b|\bmoved to\b|\bthat change\b",
    )
    if not earlier:
        return None
    if has(text, r"\bmemo|\bnote\b"):
        return "f.last_out_memo" if "MFS_CASHOUT" in types_in(text) else "f.last_memo"
    if has(text, r"\breset\b") and has(text, r"method|how|\bway\b|\bby\b|through|\bvia\b|done|\bused\b"):
        return "f.last_reset_method"
    if has(text, r"device") and has(text, r"chang|moved|switch|new device"):
        return "f.new_device"
    return None


def since_subject(text):
    """Minutes since the latest event of some kind."""
    if has(text, r"\bsim\b"):
        return "f.mins_since_sim_swap"
    if has(text, r"beneficiar|(?:add|sav)(?:ed|ing)\b.*\bpayee|payee.*\b(?:added|saved)"):
        return "counterparty.mins_since_beneficiary_add"
    if has(text, r"\bpassword\b|\breset\b"):
        return "f.mins_since_reset"
    if has(text, FAILED) and has(text, r"log|sign"):
        return "f.mins_since_fail"
    if has(text, r"\bdevice") and has(text, r"chang|mov|switch|new device|replac"):
        return "f.mins_since_device_change"
    types = types_in(text)
    if types >= OUT or has(text, r"outgoing payment"):
        return "f.mins_since_out"
    if "LOGIN" in types or has(text, r"log(?:ged)?[- ]?in|sign(?:ed)?[- ]?in"):
        return "f.mins_since_login"
    return UNDEFINED


# Fields that money-out events never carry. At rule time they are always missing.
ONLY_ON_OTHER_EVENTS = [
    ("event.beneficiary.account_id", r"beneficiary add.*|saved (?:as a )?payee|payee saved|saved as a payee"),
    ("event.old_device_id", r"device before (?:the|this) (?:device )?change|\bold device"),
    ("event.new_device_id", r"device after (?:the|this) (?:device )?change"),
    ("event.ref_seq", r"sequence number|\bseq\b"),
    ("event.verdict", r"verdict"),
    ("event.source_country", r"remittance"),
    ("event.source", r"\bsalary\b"),
    ("event.method", r"\breset\b"),
    ("event.success", r"log(?:ged)?[- ]?in\b.*(?:work|succe)|success of (?:the|this) login"),
]
OWNED = r"(?:device|customer|payee|merchant|account|card|agent)'?s? (?:own )?(?:trust|risk|occupation|job|profession|reputation|credit|nationality|income|gender|phone|email|ip|rating|kyc|score|employer|marital|education|browser|operating)"


def field_subject(text):
    """An event field or a built-in fact. Order matters: the most specific wording comes first."""
    for field, pattern in ONLY_ON_OTHER_EVENTS:
        if has(text, pattern):
            return field
    if has(
        text,
        r"\b(?:goes|going|went|sent|made|paid|is|was|transfer\w*|money|payment) (?:in)?to (?:the )?account\b|\b(?:paying|pays|paid) (?:the )?account\b",
    ):
        return "event.counterparty.account_id"
    if has(text, r"\baccount (?:still |only |currently |now )*(?:holds?|held|has|had)(?: only| just)?\s+cmp\s+taka"):
        return "account.balance"
    payee = r"\bpayee|\brecipient|\breceiver|receiving account|account (?:receiving|being paid)|\bcounterparty"
    if has(text, OWNED):
        return UNDEFINED
    if has(text, r"percent|%|share of|times 100|multiplied by 100|x 100|proportion"):
        return "txn.amount_pct_of_monthly_avg"
    if has(
        text,
        r"average monthly|monthly average|monthly out|avg|usually (?:sends?|spends?) .*month|a month on average|per month|average month",
    ):
        return "event.customer.avg_monthly_out"
    if has(
        text,
        r"\bbalance\b|still (?:spend|have|had)|could (?:still )?spend|\bavailable\b|left to spend|\btaka to spend|spendable",
    ):
        return "account.balance"
    if has(text, r"\bhour\b|\bclock\b|o'clock"):
        return "txn.hour"
    if has(text, r"confirmed") and has(text, r"fraud"):
        return "counterparty.confirmed_fraud"
    if has(text, r"days?") and has(text, r"first (?:ever )?(?:paid|payment|sent|transfer|pay)|first time"):
        return "counterparty.first_seen_days"
    if has(text, r"\bdate\b") and has(text, r"first"):
        return "event.counterparty.first_seen"
    if has(
        text,
        r"never (?:\w+ ){0,3}(?:paid|sent|transferred|pay)|not (?:\w+ ){0,2}paid (?:\w+ ){0,3}before|\bnew\b.*" + f"(?:{payee})",
        f"(?:{payee})" + r".*\b(?:is|was|being) (?:\w+ )?new\b",
        r"first[- ]time payee|never[- ](?:before[- ])?paid|first (?:ever )?(?:payment|transfer) to|\b(?:pay|send|transfer)\w*\b.*\bfor the first time|paid (?:\w+ ){0,3}before|\bpaid (?:this|the|that) (?:payee|recipient|person)|brand[- ]new|first time (?:they|the customer|this customer)",
    ):
        return "counterparty.is_new"
    if has(
        text,
        r"opened|\baccount (?:has|had) (?:only |already )?been open\b|account (?:is|has been|was) .*\bold\b|age of the (?:customer's |customer )?account|account(?:'s|s)? age|days old|old is the account|account age",
    ):
        return "event.customer.account_age_days"
    if has(text, r"\bactive\b|\binactive\b|activity|dormant|idle|last used"):
        return "event.customer.last_active_days"
    if has(text, r"\bage band\b|\bage group\b|\baged\b|\bage\b|years old"):
        return "event.customer.age_band"
    if has(text, r"\bmemo\b|\bnote\b"):
        return "event.memo"
    if has(text, r"\bmerchant|\bshop\b|\bstore\b"):
        if has(text, r"country|abroad|based in|located|\b(?:is|was|are|were) (?:in|from)\b"):
            return "event.merchant.country"
        if has(text, r"categor|sells?|kind|type|sort"):
            return "event.merchant.category"
        return "event.merchant.id"
    if has(text, r"(?:type|kind) of (?:this |the )?event|event type"):
        return "event.type"
    if has(text, r"\bbill(?:er)?s?\b") and (has(text, r"categor|kind|type|sort|what") or has(text, r"\bq\d|\blist\d")):
        return "event.biller_category"
    if has(text, r"\bagents?\b|\bcash (?:was |is |being )*(?:paid|handed|given) out\b"):
        return "event.agent_id"
    if has(text, payee):
        if has(
            text,
            r"\bbank(?:s|ed|ing)?\b|\bheld (?:at|in|with)\b|\bholds? (?:their|its|an|the) account (?:at|in|with)\b|\b(?:payee|recipient)\w* (?:is )?(?:at|with) (?:q\d|oneof|noneof)",
        ):
            return "event.counterparty.bank"
        if has(text, r"\bname|\bcalled\b"):
            return "event.counterparty.name"
        return "event.counterparty.account_id"
    home = r"\bhome\b|\busual(?:ly)? (?:city|place|district|location|area|town|geo)|usual"
    if has(text, home):
        if has(text, r"^\s*(?:the |this )?customer's (?:usual|home) (?:city|district|place|location|town|area) (?:is|was) ") and not has(
            text, r"\btrue\b|\bfalse\b"
        ):
            return "event.customer.home_geo"
        if has(text, r"\bq\d|\blist\d") and not has(text, r"\btrue\b|\bfalse\b|\bwhether\b"):
            return "event.customer.home_geo"
        return "txn.geo_is_home"
    if has(text, r"\bsegment\b"):
        return "event.customer.segment"
    if has(text, r"\brail\b"):
        return "event.rail"
    if has(
        text,
        r"entry mode|how the card|card (?:was|is) (?:being )?used|card (?:was|is) entered",
    ):
        return "event.entry_mode"
    if has(text, r"\bdevice\b"):
        return "event.device_id"
    if has(text, r"^\s*(?:the |this )?card (?:that was |being )?used(?: for (?:this|the) (?:payment|event))? (?:is|was) "):
        return "event.card_id"
    if has(text, r"\bcard\b") and has(text, r"\bq\d|\blist\d") and not has(text, r"type|kind"):
        return "event.card_id"
    if has(
        text,
        r"(?:type|kind|sort) of (?:this |the )?(?:event|payment|transaction)|event type|(?:event|payment|transaction)(?:'s)? (?:type|kind)",
    ):
        return "event.type"
    if has(text, r"\bamount\b|\btaka\b|\bworth\b"):
        return "event.amount"
    if has(
        text,
        r"\bmade (?:this \w+ )?(?:from|in|at)\b|\bplaces\b|\bwhere\b|\bplace\b|\bcity\b|\bdistrict\b|\blocation\b|comes? from|coming from|took place|takes place|happen(?:s|ed|ing)? in|\bplace\b",
    ):
        return "event.geo"
    if has(text, r"own account|customer's account\b"):
        return "event.account_id"
    if has(
        text,
        r"customer (?:id|number|identifier)|\bcustomer\b.*\bq\d|\bcustomer\b.*\blist\d",
    ):
        return "event.customer.id"
    if has(text, r"\baccount\b"):
        return "event.account_id"
    return None


BOOLEAN = {
    "counterparty.is_new",
    "counterparty.confirmed_fraud",
    "txn.geo_is_home",
    "event.success",
}
NEGATED = r"\b(?:is|are|was|were|has|have|had|do|does|did|could|can) not\b|\bnot (?:made|from|in|yet|been|at|confirmed|a|new)\b|\bnever been confirmed|outside|away from|different from|somewhere other"


WHETHER = r"\bwhether (?:or not )?(?!by\b|as\b|through\b|from\b|via\b)"


def implicit_boolean(fact, text):
    """Truth value of a yes/no phrase that has no 'is true' or 'is false'."""
    if fact == "counterparty.is_new":
        if has(text, r"\bnever\b|first (?:ever )?(?:payment|transfer) to|not (?:\w+ ){0,2}paid|\bfirst[- ]time\b|first time"):
            return True
        if has(
            text,
            r"\bnot (?:a )?(?:brand[- ])?new\b|\bpaid\b",
        ):
            return False
        return True
    return not has(text, NEGATED)


def subject_of(text, window):
    if has(text, r"risk score|\bscore\b|\brating\b|reputation"):
        return UNDEFINED
    if window is not None:
        return history_subject(text, window)

    ago = has(
        text,
        r"minutes? ago|minutes? (?:have |had |has )?(?:\w+ )?(?:passed |gone by |elapsed )?since|since .*minutes?|minutes? (?:earlier|old)|how (?:long|many minutes)|minutes?.*\bsince\b|minutes? (?:passed|went by|elapsed)|time since",
    )
    if ago or has(text, r"\bsim\b"):
        found = since_subject(text)
        if found != UNDEFINED or ago:
            return found
    latest = last_value_subject(text)
    if latest:
        return latest
    field = field_subject(text)
    if field in (
        None,
        "event.amount",
        "event.account_id",
        "event.device_id",
        "event.geo",
    ):
        since = since_subject(text)
        if since != UNDEFINED and has(
            text,
            r"tonight|ever|never|at all|\bsince\b|\blatest\b|\blast\b|this night|\bmissing\b|minutes?",
        ):
            return since
    return field


BARE = r"^\s*(?:(?:that|then|if|and|or|also|is|was|be) )*(?:[gl]te-?\d+|(?:at least|at most|no more than|no less than|more than|less than) -?\d+)(?: taka| minutes?| days?| percent| times)?(?: ago)?\s*$"
BARE_RE = re.compile(BARE)
TEXT_FACTS = {
    "event.device_id",
    "event.card_id",
    "event.agent_id",
    "event.merchant.id",
    "event.counterparty.account_id",
    "f.new_device",
    "f.last_memo",
    "f.last_out_memo",
}
HAPPENED = {"f.new_device": "device change", "f.last_reset_method": "password reset"}


def with_window(feature, window):
    """ "2 or more times in the 20 minutes ... and 5 or more times in the 60 minutes ...": the same count, another window."""
    f = FEATURES[feature]
    same = [
        n
        for n, g in FEATURES.items()
        if (g.agg, g.types, g.key, g.field, g.where, g.current, g.window) == (f.agg, f.types, f.key, f.field, f.where, f.current, window)
    ]
    return same[0] if same else UNDEFINED


def sum_for(feature):
    """The total that goes with a count of the same payments: "number 3 or more and add up to 40000 Taka"."""
    f = FEATURES[feature]
    return next(
        (
            n
            for n, g in FEATURES.items()
            if g.agg == "sum" and (g.types, g.key, g.window, g.where, g.current) == (f.types, f.key, f.window, f.where, f.current)
        ),
        None,
    )


PRONOUN = r"^\s*(?:(?:that|then|if|and|or|also) )*(?:it|that|its value|the value|the total|the sum|the count)(?: (?:is|was|has|also))*\s+(?:containsany|oneof|noneof|gte|lte|at least|no more|more than|less than|equal|not equal|exactly|something other|ismissing|q\d)"


def leaf(text, quoted, lists, previous=None):
    """Compile one comparison, or return None when the words do not form a complete one."""
    text = f" {text} "
    window, rest = find_window(text)

    pronoun = previous if previous and has(text, PRONOUN, BARE) else None
    m = re.search(r"^\s*(?:and )?(?:by|through|using|via|with) (q\d+)\s*$", text)
    if previous == "f.mins_since_reset" and m:
        return {"fact": "f.last_reset_method", "op": "eq", "value": quoted[m[1]]}
    if previous in HAPPENED and has(
        text,
        r"^\s*(?:and |also )*(?:happened|took place|came|was done)\b.*minutes? ago",
        r"^\s*(?:(?:and|that|then|also) )*(?:it|that|this|which|change|reset|the \w+) (?:\w+ )?(?:happened|was|took place|came|occurred)\b.*minutes? ago",
    ):
        return leaf(f"minutes since {HAPPENED[previous]} {text}", quoted, lists)
    if previous in FEATURES and has(text, r"\b(?:add(?:s|ed|ing)? up to|come to|comes to|total(?:s|led|ling)?)\b") and window is None:
        total = sum_for(previous)
        number = numeric_operator(rest)
        if total and number:
            return {"fact": total, "op": number[0], "value": number[1]}
    if previous in FEATURES and window is not None:
        number = numeric_operator(rest)
        if number and not re.sub(
            r"\b(?:cmp|taka|times?|win|in|before|this|that|the|one|event|it|and|also|or|by|has|have|had|then)\b|[\s,]", "", number[2]
        ):
            return {"fact": with_window(previous, window), "op": number[0], "value": number[1]}
    if previous in FEATURES and FEATURES[previous].key == "device_id" and window is not None and same_key(rest, None) is None:
        rest += " same device "

    # Amounts that belong to a feature's own definition, not to the comparison.
    amount = r"(?:\b(?:of|worth|for|each|with amounts? of|with an amount of|whose amount (?:is|was)|that were|which were) )*"
    subject_text = rest
    for number, limit, fits in (
        ("10000", r"(?:at least 10000|gte10000)", window == 60 and has(rest, r"\bdevice\b")),
        ("100", r"(?:at most 100|no more than 100|lte100)", window == 10 and has(rest, r"\bcard\b")),
    ):
        if fits:
            shorter = re.sub(rf"{amount}{limit}(?!\d)(?: taka)?(?: each)?", " ", rest, count=1)
            if shorter != rest and has(shorter, r"\d|ismissing|\blist|\btrue\b|\bfalse\b"):
                rest, subject_text = shorter, f"{shorter} {number} "
                break

    def done(op, value=None, text_for_subject=None):
        fact = subject_of(subject_text if text_for_subject is None else text_for_subject, window) or pronoun
        if fact is None:
            return None
        return {"fact": fact, "op": op, "value": value}

    # An aggregate without its window is not complete yet: the window follows after a comma.
    if window is None and has(
        rest,
        r"(?<!\bsequence )\bnumber of\b(?! (?:(?:whole|full|complete|calendar) )*(?:days|minutes))"
        r"|\btotal\b|\bsum\b|\bhow many\b(?! (?:(?:whole|full|complete|calendar) )*(?:days|minutes))|\blargest\b|\bbiggest\b|\bhighest\b",
    ):
        return None

    m = re.search(r"\b(?:(not) )?(?:equal(?:s)?(?: to)?|is|other than) null\b", rest)
    if m and not has(rest, r"\bismissing\b"):
        return done("neq" if m[1] or has(rest, r"other than null") else "eq", None)

    if has(rest, r"\bismissing\b"):
        negative = has(rest, r"not ismissing|never ismissing")
        found = done("is_missing")
        if found and has(rest, WHETHER) and found["fact"] not in BOOLEAN:
            found["fact"] = UNDEFINED  # "whether the device is rooted": a yes/no property that the table does not have
        return {"not": found} if found and negative else found

    for op, pattern in (
        ("contains_any", r"containsany (list\d+)"),
        ("not_in", r"noneof (list\d+)"),
        ("in", r"oneof (list\d+)"),
    ):
        m = re.search(pattern, rest)
        if m:
            items = lists[m[1]]
            fact = subject_of(subject_text, window) or pronoun
            if items and all(type_of(re.sub(r"^(?:an?|the) ", "", i)) for i in items):
                fact = "event.type"
            for field in ENUMS:
                if items and all(enum_value(field, i) and not re.match(r"q\d", i) for i in items):
                    fact = field  # "one of these segments: STUDENT, GENERAL"
            if fact is None:
                return None
            return {"fact": fact, "op": op, "value": typed_list(fact, items, quoted)}

    number = numeric_operator(rest)
    if number and not (window is None and has(rest, r"\baged?\b(?! of the (?:\w+'s )?account)|\bage band\b")):
        op, value, without = number
        subject = without + subject_text[len(rest) :]
        fact = subject_of(subject, window) or pronoun
        if BARE_RE.search(text) and pronoun:
            fact = pronoun
        elif window is None and FEATURES.get(fact) and FEATURES[fact].agg == "minutes_since" and not has(rest, r"\bminutes?\b") and not pronoun:
            fact = UNDEFINED  # a distance or a number of something else
        elif FEATURES.get(fact) and FEATURES[fact].agg in ("count", "distinct") and has(without, r"cmp\s+taka"):
            fact = UNDEFINED  # "payments of 500 Taka or less": a filter that the table does not have
        if fact == "counterparty.is_new" and has(without, r"cmp\s+taka") and not has(without, r"\bpayees\b|\brecipients\b|\bthose\b"):
            amount = {"fact": "event.amount", "op": op, "value": value}
            return {"all": [amount, {"fact": fact, "op": "eq", "value": implicit_boolean(fact, without)}]}
        if fact in TEXT_FACTS:
            return None  # a boundary never fits a text: the comparison goes on
        if fact in BOOLEAN:
            return None  # "20000 Taka or more to payees it had never paid before, in the 90 minutes ..."
        if fact is None and has(without, r"cmp taka|cmp$|taka"):
            fact = "event.amount"
        if fact is None:
            return None
        return {"fact": fact, "op": op, "value": value}

    negative = r"(?:is|are|was|were) not equal to|(?:does|do|did) not equal|(?:something |anything |anyone |a \w+ |any \w+ )?other than"
    op = "neq" if has(rest, negative) else "eq"
    equals = rf"(?:{negative}|(?:is |are |was |were )?(?:exactly )?equal(?:s|led)?(?: to)?|is exactly|is|was|are|were|being|of|called|named|by|says?|reads?)"
    m = re.search(
        rf"\b{equals} (?:exactly )?(?:the (?:string|text|word|value|date) )?(q\d+)\b",
        rest,
    ) or re.search(r"\b(?:string|text) (q\d+)\b", rest)
    if m:
        return done(op, quoted[m[1]])
    m = re.search(
        rf"\b{equals} (?:exactly )?(?:the (?:boolean|value|boolean value) )?(true|false)\b",
        rest,
    )
    if m:
        fact = subject_of(subject_text, window) or pronoun
        if fact == "event.geo":
            fact = "txn.geo_is_home"
        if fact and fact not in BOOLEAN and has(rest, WHETHER):
            fact = UNDEFINED
        return {"fact": fact, "op": op, "value": m[1] == "true"} if fact else None
    m = re.search(
        rf"\b{equals} (?:exactly )?(?:the (?:number|integer|value) )?{NUMBER}\b(?!-)",
        rest,
    )
    if m and not has(rest, r"\baged?\b(?! of the (?:\w+'s )?account)|\bage band\b"):
        return done(op, int(m[1]), subject_text[:])
    m = re.search(r"\bexactly (-?\d+)\b", rest)
    if m:
        return done("eq", int(m[1]))
    if window is not None:
        # "has failed to log in 3 times", "no earlier card payments"
        if has(rest, r"\bno\b|\bnot any\b|\bnone\b"):
            return done("eq", 0)
        m = re.search(r"\b(\d+) (?:times|different|failed|earlier)\b", rest)
        return done("eq", int(m[1])) if m else None

    m = re.search(r"\bq\d+\b", rest)
    if m and not has(rest, r"ignoring|containsany|oneof|noneof"):
        found = done(op, quoted[m[0]])
        if found:
            return found

    # Enum values and yes/no facts said in plain words.
    fact = field_subject(rest)
    if fact in BOOLEAN:
        return {"fact": fact, "op": "eq", "value": implicit_boolean(fact, rest)}
    if has(rest, THIS_TOO, NOT_THIS) and not has(rest, r"\bpayee|\brail\b"):
        return None  # "counting this transfer too" refines a neighbouring comparison
    for field in (
        "event.customer.age_band",
        "event.rail",
        "event.customer.segment",
        "event.entry_mode",
    ):
        value = enum_value(field, rest)
        if value and (
            fact
            in (
                None,
                field,
                "event.account_id",
                "event.card_id",
                "event.type",
                "event.geo",
                "event.customer.id",
            )
            or field != "event.customer.segment"
        ):
            if field == "event.rail" and value == "INTERNAL" and not has(rest, r"internal|transfer|rail|sent|bank"):
                continue
            return plain_enum(field, value, rest, op)
    if fact in {f for f, _ in ONLY_ON_OTHER_EVENTS} and not has(rest, r"\bsince\b|\blatest\b|\blast\b"):
        return {"fact": fact, "op": op, "value": None}
    kinds = types_in(rest)
    if len(kinds) == 1 and fact in (None, "event.type", "event.account_id"):
        return plain_enum("event.type", kinds.pop(), rest, op)
    if len(kinds) > 1 and fact in (None, "event.type"):
        order = re.search(r"types((?:_[a-z]+)+)", rest)
        names = [TYPE_CODES[c] for c in order[1][1:].split("_")] if order else sorted(kinds)
        return {"fact": "event.type", "op": "in", "value": names}
    return None


def implied(text, found):
    """Comparisons said in passing next to another one: "an elderly customer sending this by NPSB ..."."""
    extra, facts = [], {c.get("fact") for c in found.get("all") or [found]}
    text = re.sub(r"types(?:_[a-z]+)+", " ", text)
    if "event.customer.segment" not in facts:
        m = re.search(r"\b(elderly|salaried|business|general) (?:segment )?customers?\b|\b(students?)\b|\b(expat(?:riate)? famil(?:y|ies))\b", text)
        if m and not has(text, r"\bnot (?:an? )?(?:elderly|salaried|business|general|student|expat)"):
            extra.append({"fact": "event.customer.segment", "op": "eq", "value": enum_value("event.customer.segment", m[0])})
    if "event.rail" not in facts:
        m = re.search(
            r"\b(?:by|over|via|through|using|on) (?:the )?(npsb|beftn|rtgs)\b|\b(npsb|beftn|rtgs|internal) (?:transfers?|payments?)\b", text
        )
        if m and not has(text, r"\bnot (?:\w+ ){0,3}(?:npsb|beftn|rtgs|internal)\b"):
            extra.append({"fact": "event.rail", "op": "eq", "value": (m[1] or m[2]).upper()})
    if "event.entry_mode" not in facts and find_window(text)[0] is None and not has(text, r"\bnot (?:\w+ ){0,3}(?:online|pos|point)\b|\bwhether\b"):
        mode = enum_value("event.entry_mode", text)
        if mode:
            extra.append({"fact": "event.entry_mode", "op": "eq", "value": mode})
    if facts.isdisjoint({"event.amount", None}) and find_window(text)[0] is None:
        first = numeric_operator(text)
        second = first and numeric_operator(first[2])
        if second and has(second[2], r"\b(?:payment|transfer|cash[- ]?out|bill|amount|sends?|pays?|paying|sending)\b.*\bcmp\s+taka"):
            extra.append({"fact": "event.amount", "op": second[0], "value": second[1]})
    if "event.type" not in facts and find_window(text)[0] is None:
        m = re.search(
            r"^\s*(?:if |when |for )?(?:it is |this is )?(?:an? )?((?:mfs )?cash-?outs?|card payments?|bill payments?|(?:internal |npsb |rtgs |beftn )?transfers?) (?:that|which|of|for|worth|made|where|when|to|with)\b|\b(?:on|as) an? (card payment|bill payment|(?:mfs )?cash-?out)\s*$",
            text,
        )
        if not m and facts & {"event.amount", "txn.amount_pct_of_monthly_avg"}:
            m = re.search(r"\b(?:an?|this(?! transfer)) ((?:mfs )?cash-?out|card payment|bill payment|transfer) (?:of|for|worth|is)\b()", text)
        if not m and has(text, r"\bpay(?:s|ing) (?:a|the|their) bill\b"):
            extra.append({"fact": "event.type", "op": "eq", "value": "BILL_PAY"})
        if m:
            extra.append({"fact": "event.type", "op": "eq", "value": type_of(re.sub(r"^(?:internal|npsb|rtgs|beftn) ", "", m[1] or m[2]))})
    return extra


def plain_enum(field, value, text, op):
    if op == "eq" and has(text, r"\b(?:is|are|was|were) not\b"):
        return {"not": {"fact": field, "op": "eq", "value": value}}
    return {"fact": field, "op": op, "value": value}


def typed_list(fact, items, quoted):
    """Resolve list items: quoted strings, numbers, booleans, or enum values in plain words."""
    out = []
    for item in items:
        item = re.sub(r"^the (?:boolean|value) ", "", item.strip())
        m = re.search(r"\bq\d+\b", item)
        if m:
            out.append(quoted[m[0]])
        elif item in ("true", "false"):
            out.append(item == "true")
        elif fact in ENUMS or fact == "event.type":
            out.append(enum_value(fact, item) or item)
        elif item == "null":
            out.append(None)
        elif re.fullmatch(r"(?:the number )?-?\d+(?: taka| minutes?| days?)?", item):
            out.append(int(re.search(r"-?\d+", item)[0]))
        else:
            out.append(item)
    return out
