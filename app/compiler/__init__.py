"""Turns a spoken ruleset into an executable one."""

import functools

from app.compiler.parser import parse_rule
from app.rules import Ruleset

parse = functools.lru_cache(maxsize=2000)(parse_rule)  # the same rule is often sent again unchanged


async def compile_ruleset(spoken):
    """Return a Ruleset, or None when a live rule cannot be understood at all."""
    compiled = []
    for rule in spoken["rules"]:
        if not rule["enabled"]:
            continue
        try:
            parsed, doubts = parse(rule["text"])
        except Exception as e:  # noqa: BLE001  the contract asks for a 422, never a crash
            print(f"rule {rule['id']} not compiled: {e!r}: {rule['text']}", flush=True)
            return None
        if doubts:
            print(f"rule {rule['id']} compiled with {doubts} doubts: {rule['text']}", flush=True)
        compiled.append({"id": rule["id"], "priority": rule["priority"], **parsed})
    return Ruleset(compiled, spoken["default"])
