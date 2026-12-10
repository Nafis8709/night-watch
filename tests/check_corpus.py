"""Compare the rule compiler with rule texts whose meaning is known.

python -m tests.check_corpus [file ...] [-v N]
"""

import json
import sys
from pathlib import Path

from app.compiler.parser import ParseError, parse_rule, tidy
from app.compiler.phrases import ONLY_ON_OTHER_EVENTS
from app.keywords import KEYWORDS

ALWAYS_MISSING = {f for f, _ in ONLY_ON_OTHER_EVENTS} | {"event.beneficiary.bank", "event.beneficiary.name"}

HERE = Path(__file__).parent


ONLY_ON = {
    "TRANSFER": ("counterparty.", "event.counterparty.", "event.rail", "f.senders", "f.payers", "f.cp_senders"),
    "CARD_TXN": ("event.merchant.", "event.entry_mode", "event.card_id", "f.card"),
    "MFS_CASHOUT": ("event.agent_id",),
    "BILL_PAY": ("event.biller_category",),
}


def implied_type(cond, siblings):
    """True for "it is a transfer" next to a comparison that only a transfer can satisfy."""
    prefixes = ONLY_ON.get(cond["value"], ()) if cond.get("fact") == "event.type" and cond["op"] == "eq" else ()
    return any(str(c.get("fact", "")).startswith(prefixes) and c["op"] != "is_missing" for c in siblings) if prefixes else False


def canonical(cond):
    """A form in which equal meanings compare equal: order and redundant grouping removed."""
    if "not" in cond:
        return ("not", canonical(cond["not"]))
    if "fact" in cond:
        fact, op, value = cond["fact"], cond["op"], cond.get("value")
        if fact not in KEYWORDS or fact in ALWAYS_MISSING:
            return ("missing", op == "is_missing")  # always the same truth value
        if op == "is_missing":
            value = None
        if isinstance(value, list):
            value = sorted(json.dumps(v, ensure_ascii=False) for v in value)
        return ("leaf", fact, op, json.dumps(value, ensure_ascii=False))
    kind = "all" if "all" in cond else "any"
    if kind == "all":
        cond = {"all": [c for c in cond["all"] if not implied_type(c, cond["all"])]}
    items = sorted({canonical(c) for c in cond[kind]}, key=repr)
    return items[0] if len(items) == 1 else (kind, tuple(items))


def same(expected, got):
    then, other = expected["then"], got["then"]
    return (
        canonical(tidy(expected["when"])) == canonical(tidy(got["when"]))
        and (then["decision"], then["reason"], bool(then.get("freeze"))) == (other["decision"], other["reason"], other["freeze"])
        and expected["stop"] == got["stop"]
    )


def brief(rule):
    if isinstance(rule, str):
        return rule

    def say(c):
        if "not" in c:
            return f"NOT {say(c['not'])}"
        if "fact" in c:
            return f"{c['fact']} {c['op']} {json.dumps(c.get('value'), ensure_ascii=False)}"
        kind = "all" if "all" in c else "any"
        return f"{kind}({'; '.join(map(say, c[kind]))})"

    then = rule["then"]
    return f"{say(rule['when'])} => {then['decision']} {then['reason']} freeze={bool(then.get('freeze'))} stop={rule['stop']}"


def run(path):
    failures, doubted_ok, sure_wrong, rows = [], 0, 0, 0
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows += 1
        rule = json.loads(line)
        try:
            got, doubts = parse_rule(rule["text"])
            ok = same(rule, got)
        except ParseError as e:
            got, doubts, ok = str(e), 1, False
        doubted_ok += ok and doubts > 0
        sure_wrong += (not ok) and doubts == 0
        if not ok:
            failures.append((rows, rule, got, doubts))
    return rows, failures, doubted_ok, sure_wrong


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    show = int(args.pop(args.index("-v") + 1)) if "-v" in args else 0
    skip = int(args.pop(args.index("-s") + 1)) if "-s" in args else 0
    paths = [a for a in args if not a.startswith("-")] or sorted(HERE.glob("corpus_*.jsonl"))
    for path in paths:
        rows, failures, doubted_ok, sure_wrong = run(path)
        print(f"{Path(path).name}: {rows - len(failures)}/{rows} correct, {doubted_ok} correct but doubted, {sure_wrong} wrong without doubt")
        for number, rule, got, doubts in failures[skip : skip + show]:
            print(f"\n#{number} doubts={doubts}\n  TEXT {rule['text']}")
            print("  WANT", brief(rule))
            print("  GOT ", brief(got))


if __name__ == "__main__":
    main()
