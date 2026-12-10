"""Compiles one spoken rule into {when, then, stop} using the conventions of Rule Language section 1.7.

Steps: normalise the wording, take out the outcome, cut the rest into comparisons and connecting
words, then rebuild the nesting from "both", "either", "all of these", counts and separators.
"""

import re
from dataclasses import dataclass

from app.compiler.clauses import split
from app.compiler.phrases import ANY_ENUM, ANY_TYPE, UNDEFINED, find_window, has, implied, last_value_subject, leaf, type_of


class ParseError(Exception):
    pass


CONTRACTIONS = [
    (r"\b(it|that|there|he|she|who|what|where)'s\b", r"\1 is"),
    (r"\b(they|we|you|who)'re\b", r"\1 are"),
    (r"\b(they|we|you|i|who|that)'ve\b", r"\1 have"),
    (r"\bcan't\b", "can not"),
    (r"\bwon't\b", "will not"),
    (r"\b(\w+)n't\b", r"\1 not"),
    (r"\bcannot\b", "can not"),
    (r"\bthey'd\b", "they had"),
]
COUNT_WORDS = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
}
COUNT = "|".join(COUNT_WORDS) + r"|\d+"

# ---- outcome -----------------------------------------------------------------

REASONS = [
    ("ACCOUNT_TAKEOVER", r"account takeovers?"),
    ("MULE_ACTIVITY", r"mule activity"),
    ("SOCIAL_ENGINEERING_SCAM", r"social[- ]engineering scams?"),
    ("CARD_TESTING", r"card testing"),
    ("DORMANT_REACTIVATION", r"dormant reactivations?"),
    ("NONE", r"no fraud reason"),
]
REASON = "|".join(p for _, p in REASONS)
IT = r"(?:it|this|that|the (?:payment|transaction|transfer|event|money|cash[- ]?out)|this (?:payment|transaction|transfer|one|event)|them)"
DECISION = re.compile(
    rf"\b(?<!account )(?!(?:approved|held|declined) (?:(?:earlier|previous|outgoing|card|bill|mfs) )*(?:payment|transfer|transaction|cash[- ]?out))(approved?|hold(?!s? (?:their|its|an) account)|held(?! (?:at|in|with|by)\b)|declined?)(?:s)?(?= |,|\.|$) ?(?:{IT}\b)?(?: for (?:the |our )?analysts?)?"
    rf"(?:,? ?(?:as|with|for|under|and (?:treat|mark|record) it as) (?:an? |it as )?(?:case of |suspected )?({REASON}))?(?: for (?:the |our )?analysts?)?"
)
FREEZE = re.compile(r"\bfreez(?:e|ing) (?:the|this|that|their) account\b(?: too| as well)?")
STOP = re.compile(
    r"\b(?:do|does|did)? ?(?:not|never) (?:\w+ )?(?:check|look at|evaluate)(?:ing)? any (?:further|more|other) rules?(?: after (?:that|this))?"
    r"|without checking any (?:further|more|other) rules?"
)
CONTINUE = re.compile(
    r"\bkeep(?:ing)? (?:on )?checking(?: the (?:rest|others?|remaining rules|other rules|rest of the rules))?(?: of the rules| after (?:that|this))?"
)
# Words that only tie the outcome to the condition.
GLUE = re.compile(
    r"\b(?:once|when|whenever|if) (?:that|this|it|the rule|all that|all of that|any of that) (?:matches|happens|is (?:so|true|the case|met)|applies|holds|fits)\b"
    r"|\bin (?:that|this|such a?|any such) cases?\b|\bwhen (?:that|this) happens\b|\bif so\b|\bin which case\b"
    r"|\bon top of (?:both of |all of |either of )?(?:those|that|these|this)\b|\bat the same time\b|\bwhich is (?:always|never) true\b"
    r"|\bfor (?:this|the) rule\b|\bas well\b|\bin addition\b|\bbesides\b"
)


def take_outcome(text):
    decision = reason = None
    for m in DECISION.finditer(text):
        if decision is None or (reason is None and m[2]):
            decision, reason = {"a": "APPROVE", "h": "HOLD", "d": "DECLINE"}[m[1][0]], m[2] or reason
    if decision is None:
        raise ParseError("no decision")
    if reason is None:
        m = re.search(REASON, text)
        reason = m[0] if m else "no fraud reason"
    code = next(c for c, p in REASONS if re.fullmatch(p, reason))
    freeze = bool(FREEZE.search(text))
    stop = bool(STOP.search(text))
    for pattern in (DECISION, FREEZE, STOP, CONTINUE):
        text = pattern.sub(" # ", text)
    text = re.sub(rf"(?:\b(?:as|with|for) )?(?:an? )?(?:{REASON})\b", " # ", text)
    return (
        {
            "decision": decision,
            "reason": code,
            "freeze": freeze and decision == "DECLINE",
        },
        stop,
        text,
    )


# ---- normalisation -------------------------------------------------------------

ITEM = r"(?:the (?:number|string|boolean|value) )?(?:q\d+|-?\d+(?![\d-])|true|false|null)"
SEP = r"(?:,? (?:or|and) |, ?)"


class Text:
    def __init__(self, raw):
        self.quoted, self.lists = {}, {}
        text = re.sub(r'"([^"]*)"', self._quote, raw)  # first, so that quoted text stays exactly as written
        text = text.translate(str.maketrans({"“": '"', "”": '"', "’": "'", "‘": "'", "—": ", ", "–": "-", "\n": " "}))
        text = re.sub(r'"([^"]*)"', self._quote, text).lower()
        for pattern, new in CONTRACTIONS:
            text = re.sub(pattern, new, text)
        text = re.sub(r"\((?:\d|[a-h]|i{1,3}|iv|v)\)", " ", text)  # (1), (a): list numbering
        self.text = re.sub(r"\s+([,;:.)?!])", r"\1", re.sub(r"\s+", " ", text)).strip().replace("?", ".").replace("!", ".")

    def _quote(self, m):
        name = f"q{len(self.quoted)}"
        self.quoted[name] = m[1]
        return f" {name} "

    def new_list(self, items):
        name = f"list{len(self.lists)}"
        self.lists[name] = items
        return name

    def split_items(self, text):
        return [i for i in re.split(r",? (?:or|and) |, ?", text.strip(" ,:")) if i.strip()]


OF_THESE = r"(?: (?:these (?:\w+ )?\w+s(?=:)|these|the following|those|this list|this|the values?|the list))?(?: (?:\w+ )?(?:values?|words?|ones|places?|options|strings|numbers|categories|countries|texts?|phrases|list))?"
PLAIN = rf"(?:an? |the )?(?:{ANY_TYPE}|{ANY_ENUM})(?: customers?| famil(?:y|ies)| transfers?| payments?)?"


def list_noun(m):
    """What "one of these MFS agents: ..." is about."""
    lead = m[0][: m.start(1) - m.start(0)]
    return re.sub(
        r"\b(?:any|either|one|none|not|neither|of|these|the|following|those|this|list|values?|number|string|boolean)\b|[:,]", " ", lead
    ).strip()


def normalise(t):
    s = t.text
    s = re.sub(
        r"\(?,? ?(?:with )?both ends (?:of (?:the|that) window )?(?:are )?(?:included|counted|inclusive),?\)?",
        " ",
        s,
    )
    s = re.sub(r"\bq(\d+) s\b", r"q\1", s)
    s = re.sub(r"\bcalendar days\b", "days", s)
    s = re.sub(r"\b(?:missing|absent) or null\b|\bnull or missing\b", "ismissing", s)
    s = re.sub(r"\b(?:is|are|was) (?:missing|absent|null)\b", " is ismissing", s)
    s = re.sub(
        r"\b(city|place|town|area|district) or (city|place|town|area|district)\b",
        r"\1",
        s,
    )

    s = re.sub(r"\ball of (?:this|the following) list of (?:\w+ )?conditions? (?:is|are) (?:met|true):", "all of these:", s)
    s = re.sub(
        r"\b(?:both|all)(?: (?:of )?(?:these|them|those|two|three|four))*(?: (?:things|conditions))? (?:being|are|is|must be|have to be)? ?(?:true|met|the case)(?=[.,;]|$)",
        " ",
        s,
    )

    # Empty groups of conditions, then empty value lists.
    s = re.sub(
        r"\b(?:all|every one|each) (?:of )?(?:the conditions (?:in|of) )?an? empty (?:list|group|set)(?: of (?:conditions|things|checks))?(?: (?:is|are|being) (?:met|true|satisfied))?",
        " emptyall ",
        s,
    )
    s = re.sub(
        r"\b(?:any(?: one)?|at least (?:one|1)|one) (?:of )?(?:the conditions (?:in|of) )?an? empty (?:list|group|set)(?: of (?:conditions|things|checks))(?: (?:is|are|being) (?:met|true|satisfied))?",
        " emptyany ",
        s,
    )
    empty = r"(?:of )?(?:the (?:values|words|items) (?:in|of) )?an? empty (?:list|set)(?: of (?:values|words|strings|items|texts|numbers|places|\w+))?(?:,? ignoring case)?"
    s = re.sub(
        rf"\bcontains? (?:any|one|at least one)(?: one)? {empty}",
        lambda m: f"containsany {t.new_list([])}",
        s,
    )
    s = re.sub(rf"\bnone {empty}", lambda m: f"noneof {t.new_list([])}", s)
    s = re.sub(rf"\b(?:any )?(?:one|any) {empty}", lambda m: f"oneof {t.new_list([])}", s)

    # Value lists.
    values = rf"({ITEM}(?:{SEP}{ITEM})*)"
    case = r"(?:,? ?\(?(?:ignoring|regardless of|no matter the|whatever the)(?: upper or lower)? case\)?)?"
    s = re.sub(
        rf"\bcontain(?:s|ed|ing)? (?:at least )?(?:any|one)(?: one)? of{OF_THESE}{case},? ?:? ?{values}{case}",
        lambda m: f"containsany {t.new_list(t.split_items(m[1]))} ",
        s,
    )
    s = re.sub(
        rf"\bcontain(?:s|ed|ing)?{case},? ?:? ?(?:the (?:word|text) )?{values}{case}",
        lambda m: f"containsany {t.new_list(t.split_items(m[1]))} ",
        s,
    )
    s = re.sub(
        rf"\b(?:none|not any|not one|neither) of{OF_THESE},? ?:? ?{values}",
        lambda m: f"{list_noun(m)} noneof {t.new_list(t.split_items(m[1]))} ",
        s,
    )
    s = re.sub(
        rf"\b(?:any |either )?(?:one|any) of{OF_THESE},? ?:? ?{values}",
        lambda m: f"{list_noun(m)} oneof {t.new_list(t.split_items(m[1]))} ",
        s,
    )
    plain = rf"({PLAIN}(?:{SEP}{PLAIN})*)"

    def plain_list(kind):
        def build(m):
            words = t.split_items(m[1])
            return f"{kind} {t.new_list(words)} "

        return build

    s = re.sub(rf"\bnone of{OF_THESE},? ?:? ?{plain}", plain_list("noneof"), s)
    s = re.sub(rf"\b(?:any )?one of{OF_THESE},? ?:? ?{plain}", plain_list("oneof"), s)

    # Groups of event types: "(transfers, MFS cash-outs, card payments or bill payments)".
    kind = rf"(?:an? |the |any )?(?:earlier |previous )?(?:{ANY_TYPE})"
    s = re.sub(rf"\(? ?\b({kind}(?:(?:,? (?:or|and) |, ?){kind})+)\b ?\)?", join_types, s)
    s = re.sub(r"\boutgoing payments?,? (types(?:_[a-z]+)+),?", r"\1", s)

    # "120 percent of the monthly average or more"
    share = r"(?<![\w-])(-?\d+)( percent| ?%)( of (?:[\w']+ ){1,9}?)or "
    s = re.sub(share + r"(?:more|greater|higher)\b", r"gte\1\2\3", s)
    s = re.sub(share + r"(?:less|lower|smaller)\b", r"lte\1\2\3", s)

    # Boundaries, so that "or more" is not read as a connecting word.
    unit = r"((?: (?:or fewer )?(?:taka|minutes?|days?|times?|percent|%|different \w+|\w+ payments?|transfers?|logins?))?)"
    s = re.sub(
        rf"(?<![\w-])(-?\d+){unit}( ago)?,? or (?:more|older|longer|higher|greater|later)\b(?! than)",
        r"gte\1\2\3",
        s,
    )
    s = re.sub(
        rf"(?<![\w-])(-?\d+){unit}( ago)?,? or (?:less|fewer|lower|smaller|sooner)\b(?! than)",
        r"lte\1\2\3",
        s,
    )
    return re.sub(r"\s+", " ", s)


def join_types(m):
    parts = [re.sub(r"^(?:an? |the |any )?(?:earlier |previous )?", "", p) for p in re.split(r",? (?:or|and) |, ?", m[1])]
    if re.match(r"an? ", m[1].strip()) and parts[-1].endswith("s"):
        return m[0]  # "this is a card payment or transfers to new payees already total ...": two comparisons
    codes = [type_of(p) for p in parts]
    if None in codes:
        return m[0]
    return " types_" + "_".join(c.lower().replace("_", "") for c in codes) + " "


# ---- cutting into tokens ---------------------------------------------------------

THINGS = r"(?:things?|conditions?|checks?|points?|facts?|statements?|signs?|tests?|parts?|items?|of (?:these|them|the following))"
HOLD = r"(?:(?:is|are|must be|has to be|have to be|be|being) )?(?:all )?(?:true|met|satisfied|hold|holds|apply|applies|happen|happens|come together|the case|line up|fit|so|(?:enough|sufficient|needed|required)(?: to)?(?: #)*)"
STRUCTURE = re.compile(
    "|".join(
        (
            r"(?P<not>\b(?:it|this) (?:is|was) not (?:the case|true) that\b:?)",
            r"(?P<empty>\bempty(?:all|any)\b)",
            rf"(?P<any>\b(?:any(?: one)?|at least (?:one|1)|one or more|(?:either )?one)(?: or more)? of (?:(?:these|the following|the|those|them) ?)?(?P<anyn>{COUNT})?(?: {THINGS})?(?: (?:below|here))?(?: {HOLD})?(?: here)? ?:|\bany one of (?P<anyn2>{COUNT}) {THINGS}(?: {HOLD})? ?:?)",
            rf"(?P<all>\b(?:all|each|every one)(?: (?P<alln>{COUNT}))?(?: of)?(?: (?:these|the following|those|them|the))?(?: (?P<alln2>{COUNT}))?(?: {THINGS})?(?: (?:below|here))?(?: {HOLD})?(?: together| at once)? ?:|\b(?:these |the following )?(?P<alln3>{COUNT}) {THINGS}(?: \w+){{0,5}} ?:|\b(?:these|the following)(?: {THINGS})?(?: {HOLD})?(?: together)? ?:)",
            r"(?P<either>\beither\b)",
            r"(?P<both>\bboth(?: of (?:these|the following)(?: \w+){0,3} ?:)?(?! ends| of (?:those|them)))",
            r"(?P<and>\band\b|\bplus\b|\bbut\b|\bwhile\b|\bwhereas\b|\balthough\b)",
            r"(?P<or>\bor\b)",
            r"(?P<sep>[,;:.()#])",
        )
    )
)


@dataclass
class Token:
    kind: str  # words, leaf, not, any, all, either, both, and, or, sep
    value: object = None


def tokenize(s):
    tokens, at = [], 0
    for m in STRUCTURE.finditer(s):
        words = s[at : m.start()].strip()
        if words:
            tokens.append(Token("words", words))
        at = m.end()
        kind = m.lastgroup if m.lastgroup in ("not", "empty", "any", "all", "either", "both", "and", "or", "sep") else None
        kind = kind or next(k for k in ("any", "all") if m[k])
        if kind == "empty":
            tokens.append(Token("leaf", {"all": []} if m[0] == "emptyall" else {"any": []}))
        elif kind in ("any", "all"):
            names = ("anyn", "anyn2") if kind == "any" else ("alln", "alln2", "alln3")
            n = next((m[g] for g in names if m[g]), None)
            tokens.append(Token(kind, COUNT_WORDS.get(n) or (int(n) if n else None)))
        else:
            tokens.append(Token(kind, m[0]))
    if s[at:].strip():
        tokens.append(Token("words", s[at:].strip()))
    return tokens


LEADING = re.compile(
    r"^(?:if|when|whenever|where|then|that|also|so|in case|provided(?: that)?|as long as|for|should|given(?: that)?|while|the moment|any time|anytime|every time)\b "
)
FILLER = re.compile(
    r"^(?:also|that|then|if|when|whenever|once|the|a|it|is|as|so|for|this|case|any|event|rule|matches|together|true|met|things?|conditions?|all|of|these|happens?)(?: (?:being|whole|statement|must|be|are|both|here|enough|also|that|then|if|when|whenever|once|the|a|it|is|as|so|for|this|case|any|event|rule|matches|together|true|met|things?|conditions?|all|of|these|happens?))*$"
)
MODIFIER = re.compile(
    r"\b(?:count|includ|exclud)\w*\b|\bthis one (?:too|as well)\b|\bminutes? before\b|\blast \d+ minutes\b|\bwindow\b|\bignoring\b|\bnot counted\b"
)


REMARK = re.compile(
    r"(?:(?:that|this|the) (?:count|total|sum|number|figure) (?:also )?(?:includ|count|exclud|leav|does not)|(?:includ|count|exclud|leav)\w+ (?:this|the current)\b)"
)


COMPARISON = re.compile(r"\b[gl]te-?\d|\b(?:at least|at most|more than|less than) -?\d|containsany|oneof|noneof|ismissing|\bq\d|\bequals?\b")


def same_boolean(a, b):
    return a.get("fact") == b.get("fact") and "fact" in a and isinstance(a["value"], bool) and isinstance(b["value"], bool)


def find_leaves(tokens, t):
    """Turn runs of words into leaves. A comparison may be spread over commas or inner 'and'/'or'."""
    out, i, doubts, previous, topic = [], 0, 0, None, None

    def in_context(words):
        """Say what "it" is when an earlier comparison was about the card."""
        if topic == "card" and has(words, r"\bits?\b") and not has(words, r"\bcard\b|types_|transfer|cash") and find_window(words)[0]:
            return f"{words} on the same card"
        return words

    def read(words):
        words = in_context(words)
        parts = split(f" {words} ", t.quoted, t.lists, previous)
        return {"all": parts} if parts else leaf(words, t.quoted, t.lists, previous)

    def known(candidate):
        return candidate and candidate.get("fact") != UNDEFINED

    while i < len(tokens):
        if tokens[i].kind != "words":
            out.append(tokens[i])
            i += 1
            continue
        text, found, end, unlisted = "", None, i, None
        for j in range(i, min(i + 10, len(tokens))):
            kind, value = tokens[j].kind, tokens[j].value
            if kind == "words":
                text += " " + LEADING.sub("", value + " ")
            elif kind == "sep":
                # "Take the biggest payment ... . If that is more than ...": one comparison in two sentences.
                unfinished = find_window(text)[0] is not None or last_value_subject(text)
                if value in ",()" or (value in ".:;" and unfinished and not COMPARISON.search(text)):
                    continue
                break
            elif kind in ("and", "or") and j > i:
                text += " " + value
                continue
            else:
                break
            candidate = read(text)
            if known(candidate):
                found, end = candidate, j
                break
            if candidate and not unlisted:
                unlisted = candidate, j
        if found:
            # Trailing words that only refine the same comparison, such as ", counting this one too".
            j = end + 1
            while j < len(tokens):
                k = j
                while k < len(tokens) and tokens[k].kind == "sep" and tokens[k].value in ",()":
                    k += 1
                if k + 1 < len(tokens) and tokens[k].kind == "and" and REMARK.match(str(tokens[k + 1].value)):
                    k += 1
                if k == j or k >= len(tokens) or tokens[k].kind != "words" or not MODIFIER.search(tokens[k].value) or read(tokens[k].value):
                    break
                text += " , " + tokens[k].value
                better = read(text)
                if known(better):
                    found = better
                end, j = k, k + 1
            extra = implied(text, found)
            previous = (found["all"][-1] if found.get("all") else found).get("fact", previous)
            topic = "card" if has(text, r"\bcard\b") else topic
            last = next((x for x in reversed(out) if x.kind != "sep"), None)
            if "whether" in text and last and last.kind == "leaf" and same_boolean(last.value, found):
                last.value.update(found)  # an explanation of the comparison just before it
            else:
                out.append(Token("leaf", {"all": [*extra, found]} if extra else found))
            i = end + 1
            continue
        if unlisted:  # a whole comparison, about something the table does not define
            out.append(Token("leaf", unlisted[0]))
            doubts += 1
            i = unlisted[1] + 1
            continue
        words = LEADING.sub("", tokens[i].value + " ").strip()
        alone = read(words)
        if alone or COMPARISON.search(words):  # about something the table does not define
            out.append(Token("leaf", alone or {"fact": UNDEFINED, "op": "eq", "value": None}))
            doubts += 1
        elif len(words.split()) > 3 and not FILLER.match(words):
            doubts += 1
        i += 1
    return out, doubts


# ---- nesting -----------------------------------------------------------------------


class Nesting:
    """Rebuilds the groups. Section 1.7 never leaves a bare "A and B or C"."""

    def __init__(self, tokens):
        self.tokens, self.i = tokens, 0

    def peek_separator(self):
        """(connecting word or None, position after the separators)."""
        self.sentence_ends = self.clause_ends = False
        word, j = None, self.i
        while j < len(self.tokens) and self.tokens[j].kind in ("sep", "and", "or"):
            if self.tokens[j].kind != "sep":
                word = self.tokens[j].kind
            elif self.tokens[j].value == ";":
                self.clause_ends = True
            elif self.tokens[j].value == ".":
                self.sentence_ends = True
            j += 1
        return word, j

    def term(self, outer_or, outer_and):
        while self.i < len(self.tokens) and self.tokens[self.i].kind in (
            "sep",
            "and",
            "or",
        ):
            self.i += 1
        if self.i >= len(self.tokens):
            return None
        token = self.tokens[self.i]
        self.i += 1
        if token.kind == "leaf":
            return token.value
        if token.kind == "not":
            child = self.term(outer_or, outer_and)
            return None if child is None else {"not": child}
        if token.kind in ("either", "any"):
            return self.group(
                "any",
                "or",
                token.value if token.kind == "any" else None,
                outer_or,
                outer_and,
                token.kind == "either",
            )
        return self.group(
            "all",
            "and",
            token.value if token.kind == "all" else None,
            outer_or,
            outer_and,
            token.kind == "both",
        )

    def joined(self, first, word, outer_or, outer_and):
        """Extend an arm of 'either ... or ...' that itself says 'A and B'."""
        items = [first]
        while self.peek_separator()[0] == word:
            self.i = self.peek_separator()[1]
            item = self.term(outer_or, outer_and)
            if item is None:
                break
            items.append(item)
        return items[0] if len(items) == 1 else {"all" if word == "and" else "any": items}

    def group(self, kind, word, count, outer_or, outer_and, pair):
        outer = outer_or if word == "or" else outer_and
        other = "and" if word == "or" else "or"
        items, closed, inner = [], False, False
        while True:
            awaiting = not closed and (not items or count is None or len(items) + 1 < count)
            item = self.term(outer_or or (word == "or" and awaiting), outer_and or (word == "and" and awaiting))
            if item is None:
                break
            found, after = self.peek_separator()
            if found == other and pair and (not closed or inner) and self.still_coming(word, after, closed):
                item = self.joined(item, other, outer_or or word == "or", outer_and or word == "and")
                inner = True
                found, after = self.peek_separator()
            items.append(item)
            if (count and len(items) >= count) or after >= len(self.tokens):
                break
            if kind == "all" and closed and (self.sentence_ends or (pair and self.clause_ends)):
                break  # "both A and B. If that holds, and C ...": the pair ended with its sentence
            if found is None:
                if closed and not count:
                    break
            elif found != word:
                break
            else:
                if closed and not count and outer:
                    break  # this connecting word belongs to the enclosing group
                closed = True
            self.i = after
        if not items:
            return None
        return items[0] if len(items) == 1 else {kind: items}

    def still_coming(self, word, start, closed):
        """Does the pair's own connecting word still follow?"""
        return closed or any(x.kind == word for x in self.tokens[start:])

    def parse(self):
        """At the top, "or" binds first: "A or B, and C" means both (A or B) and C."""
        groups = [[]]
        while True:
            found, after = self.peek_separator()
            self.i = after
            item = self.term(False, False)
            if item is None:
                break
            if found == "or" and groups[-1]:
                groups[-1].append(item)
            elif groups[-1]:
                groups.append([item])
            else:
                groups[-1].append(item)
        items = [g[0] if len(g) == 1 else {"any": g} for g in groups if g]
        if not items:
            return None
        return items[0] if len(items) == 1 else {"all": items}


def tidy(cond):
    """Flatten a group directly inside a group of the same kind; the meaning is unchanged."""
    if "not" in cond:
        return {"not": tidy(cond["not"])}
    for kind in ("all", "any"):
        if kind in cond:
            items = []
            for child in map(tidy, cond[kind]):
                items += child[kind] if child.get(kind) else [child]
            return {kind: items}
    return cond


def parse_rule(raw):
    """Return ({when, then, stop}, doubts). doubts counts wording that was not understood."""
    t = Text(raw)
    then, stop, t.text = take_outcome(t.text)
    t.text = GLUE.sub(" ", t.text)
    tokens, doubts = find_leaves(tokenize(normalise(t)), t)
    when = Nesting(tokens).parse()
    if when is None:  # nothing here that the keyword table defines: a missing fact, which never matches
        when, doubts = {"fact": UNDEFINED, "op": "eq", "value": None}, doubts + 1
    when = tidy(when)
    return {"when": when, "then": then, "stop": stop}, doubts
