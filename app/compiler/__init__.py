"""Turns a spoken ruleset into an executable one."""

from app.compiler.parser import ParseError, parse_rule
from app.rules import Ruleset


async def compile_ruleset(spoken):
    """Return a Ruleset, or None when a live rule cannot be understood at all."""
    compiled = []
    for rule in spoken["rules"]:
        if not rule["enabled"]:
            continue
        try:
            parsed, _ = parse_rule(rule["text"])
        except ParseError as e:
            print(f"rule {rule['id']} not compiled: {e}", flush=True)
            return None
        compiled.append({"id": rule["id"], "priority": rule["priority"], **parsed})
    return Ruleset(compiled, spoken["default"])
