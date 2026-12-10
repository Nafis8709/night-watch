"""Compare the rule compiler with rule texts whose meaning is known.

python -m tests.check_corpus [file ...] [-v N]
"""

import json
import sys
from pathlib import Path

from app.compiler.parser import ParseError, parse_rule, tidy
from app.keywords import KEYWORDS

HERE = Path(__file__).parent


def canonical(cond):
    """A form in which equal meanings compare equal: order and redundant grouping removed."""
    if "not" in cond:
        return ("not", canonical(cond["not"]))
    if "fact" in cond:
        fact, op, value = cond["fact"], cond["op"], cond.get("value")
        if fact not in KEYWORDS:
            return ("missing", op == "is_missing")  # always the same truth value
        if op == "is_missing":
            value = None
        if isinstance(value, list):
            value = sorted(json.dumps(v, ensure_ascii=False) for v in value)
        return ("leaf", fact, op, json.dumps(value, ensure_ascii=False))
    kind = "all" if "all" in cond else "any"
    items = sorted({canonical(c) for c in cond[kind]}, key=repr)
    return items[0] if len(items) == 1 else (kind, tuple(items))


def same(expected, got):
    then, other = expected["then"], got["then"]
    return (
        canonical(tidy(expected["when"])) == canonical(tidy(got["when"]))
        and (then["decision"], then["reason"], bool(then.get("freeze")))
        == (other["decision"], other["reason"], other["freeze"])
        and expected["stop"] == got["stop"]
    )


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
    paths = [a for a in args if not a.startswith("-")] or sorted(
        HERE.glob("corpus_*.jsonl")
    )
    for path in paths:
        rows, failures, doubted_ok, sure_wrong = run(path)
        print(
            f"{Path(path).name}: {rows - len(failures)}/{rows} correct, {doubted_ok} correct but doubted, {sure_wrong} wrong without doubt"
        )
        for number, rule, got, doubts in failures[skip : skip + show]:
            print(f"\n#{number} doubts={doubts}\n  TEXT {rule['text']}")
            print(
                "  WANT",
                json.dumps(
                    {k: rule[k] for k in ("when", "then", "stop")}, ensure_ascii=False
                ),
            )
            print("  GOT ", json.dumps(got, ensure_ascii=False))


if __name__ == "__main__":
    main()
