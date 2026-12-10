"""One night: puts events in order, keeps the ledger and answers each event once."""

import asyncio
import json
import traceback
from datetime import datetime

from app.keywords import MONEY_IN, MONEY_OUT
from app.rules import Ruleset
from app.validation import ApiError

IN_FLIGHT_GRACE = 0.3  # seconds on top of the gap timeout, for requests already on the wire


def ack():
    return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


class Slot:
    """An event that has arrived, and its answer once it has had its turn."""

    def __init__(self, payload, event, compiling):
        loop = asyncio.get_running_loop()
        self.payload, self.event, self.compiling = payload, event, compiling
        self.arrived = loop.time()
        self.answer = loop.create_future()  # (status, body)


class Night:
    def __init__(self, config, compile_ruleset):
        self.compile_ruleset = compile_ruleset
        self.gap = config["gap_timeout_ms"] / 1000 + IN_FLIGHT_GRACE
        self.capacity = config["hold_capacity_per_hour"]
        self.balances = {a["account_id"]: a["balance"] for a in config["accounts"]}
        self.ruleset = Ruleset([], config["rules"]["default"])
        self.frozen = set()
        self.fraud_payees = set()
        self.holds_by_hour = {}
        self.open_holds = {}  # seq -> event
        self.history = []  # (epoch seconds, event) in seq order
        self.processed = {}  # seq -> event
        self.slots = {}  # seq -> Slot, waiting or answered
        self.waiting = set()  # seqs that have not had their turn
        self.next_seq = 1
        self.arrival = asyncio.Event()
        self.runner = None

    # ---- ordering -------------------------------------------------------

    async def submit(self, payload, event):
        seq = event["seq"]
        slot = self.slots.get(seq)
        if slot is None:
            if seq < self.next_seq:
                raise ApiError(409, "STALE_SEQ")
            compiling = None
            if event["type"] in ("SESSION_START", "RULES_UPDATE"):
                # Compile on arrival, so that waiting for a turn does not add to the request time.
                rules = event["config"]["rules"] if "config" in event else event["rules"]
                compiling = asyncio.ensure_future(self.compile_ruleset(rules))
            slot = self.slots[seq] = Slot(payload, event, compiling)
            self.waiting.add(seq)
            self.arrival.set()
            if self.runner is None or self.runner.done():
                self.runner = asyncio.ensure_future(self._run())
        elif slot.payload != payload:
            raise ApiError(409, "PAYLOAD_MISMATCH")
        return await asyncio.shield(slot.answer)

    async def _run(self):
        loop = asyncio.get_running_loop()
        while self.waiting:
            if self.next_seq in self.waiting:
                slot = self.slots[self.next_seq]
                try:
                    answer = await self._process(slot)
                except Exception:  # noqa: BLE001  one bad event must not stall the night
                    traceback.print_exc()
                    answer = (500, {"error": "INTERNAL"})
                self.waiting.discard(self.next_seq)
                self.next_seq += 1
                slot.answer.set_result(answer)
                continue
            # A seq is missing. Its wait began when the first later event arrived.
            deadline = min(self.slots[s].arrived for s in self.waiting) + self.gap
            remaining = deadline - loop.time()
            if remaining <= 0:
                self.next_seq = min(self.waiting)
                continue
            self.arrival.clear()
            try:
                await asyncio.wait_for(self.arrival.wait(), remaining)
            except TimeoutError:
                pass

    # ---- processing -----------------------------------------------------

    @staticmethod
    def epoch(event):
        return int(datetime.fromisoformat(event["ts"]).timestamp())

    async def _process(self, slot):
        event = slot.event
        kind = event["type"]
        answer = (200, ack())
        if slot.compiling:
            ruleset = await slot.compiling
            if ruleset is None:
                answer = (422, {"error": "COMPILATION_FAILED"})
            else:
                self.ruleset = ruleset
        elif kind in MONEY_IN:
            self.balances[event["account_id"]] += event["amount"]
            answer = (200, self._money(event, "APPROVE", ["NONE"], why="money coming in is always credited"))
        elif kind in MONEY_OUT:
            answer = (200, self._money_out(event))
        elif kind == "ANALYST_VERDICT":
            self._verdict(event)
        self.history.append((self.epoch(event), event))
        self.processed[event["seq"]] = event
        return answer

    def _money(self, event, decision, reasons, matched=(), actions=(), facts=None, why=""):
        body = {
            "decision": decision,
            "reason_codes": reasons,
            "matched_rules": list(matched),
            "actions": list(actions),
            "balance_after": self.balances[event["account_id"]],
        }
        text = f"{decision} ({', '.join(reasons)}): {why}"
        if facts is not None:
            body["facts"] = facts
        if facts:
            shown = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in facts.items())
            text += f"; facts: {shown}"
        body["explanation"] = text + "."
        return body

    def _money_out(self, event):
        account, amount = event["account_id"], event["amount"]
        if account in self.frozen:
            return self._money(event, "DECLINE", ["ACCOUNT_FROZEN"], why="the account is frozen")
        if self.balances[account] < amount:
            why = f"available balance {self.balances[account]} is lower than {amount}"
            return self._money(event, "DECLINE", ["INSUFFICIENT_FUNDS"], why=why)

        decision, reasons, matched, facts = self.ruleset.evaluate(event, self)
        ids = [r["id"] for r in matched]
        why = f"matched {', '.join(ids)}" if ids else "no rule matched, default applied"

        if decision == "HOLD":
            hour = event["ts"][:13]
            if self.holds_by_hour.get(hour, 0) >= self.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
                why += ", but analyst capacity for this hour is used up"
            else:
                self.holds_by_hour[hour] = self.holds_by_hour.get(hour, 0) + 1

        actions = []
        if decision == "DECLINE":
            if any(r["then"]["decision"] == "DECLINE" and r["then"]["freeze"] for r in matched):
                self.frozen.add(account)
                actions = [{"type": "FREEZE", "account_id": account}]
        else:
            self.balances[account] -= amount
            if decision == "HOLD":
                self.open_holds[event["seq"]] = event
            else:
                self._credit_receiver(event)
        return self._money(event, decision, reasons, ids, actions, facts, why)

    def _credit_receiver(self, event):
        if event.get("rail") == "INTERNAL":
            self.balances[event["counterparty"]["account_id"]] += event["amount"]

    def _verdict(self, verdict):
        ref_seq = verdict["ref_seq"]
        ref = self.processed.get(ref_seq)
        if ref is None:
            return
        fraud = verdict["verdict"] == "FRAUD"
        held = self.open_holds.pop(ref_seq, None)
        if held and fraud:
            self.balances[held["account_id"]] += held["amount"]
        elif held:
            self._credit_receiver(held)
        if fraud and ref["type"] == "TRANSFER":
            self.fraud_payees.add(ref["counterparty"]["account_id"])
