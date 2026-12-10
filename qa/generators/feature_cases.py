"""One isolated rule per history keyword, with reproducible fixtures."""

from qa.generators.rules import leaf, rule, ruleset
from qa.generators.scenario import Scenario, event, ts
from qa.oracle.features import FEATURES

OUT = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
PHRASES = {
    "agents_90m": "the number of different agents used for MFS cash-outs from the same account in the 90 minutes before this event, including this event",
    "bills_20m": "the number of earlier bill payments from the same account in the 20 minutes before this event",
    "cash_count_60m": "the number of earlier MFS cash-outs by the same customer in the 60 minutes before this event",
    "cash_max_45m": "the largest amount of an earlier MFS cash-out from the same account in the 45 minutes before this event",
    "cashouts_10m": "the number of earlier MFS cash-outs from the same account in the 10 minutes before this event",
    "cp_senders_30m": "the number of different sender accounts in transfers to the same payee account in the 30 minutes before this event, including this event",
    "cust_amt_60m": "the sum of amounts in earlier transfers or logins by the same customer in the 60 minutes before this event",
    "dev_big_60m": "the number of earlier transfers or MFS cash-outs of at least 10000 Taka from the same device in the 60 minutes before this event",
    "dev_fail_30m": "the number of earlier failed logins from the same device in the 30 minutes before this event",
    "dev_people_60m": "the number of different customers in earlier logins or transfers from the same device in the 60 minutes before this event",
    "devices_60m": "the number of different devices in earlier logins by the same customer in the 60 minutes before this event",
    "last_memo": "the memo of the latest earlier transfer from the same account",
    "last_out_memo": "the memo of the latest earlier transfer or MFS cash-out from the same account",
    "last_reset_method": "the method of the latest earlier password reset by the same customer",
    "mins_since_device_change": "the minutes since the customer's latest device change",
    "mins_since_fail": "the minutes since the customer's latest failed login",
    "mins_since_login": "the minutes since the customer's latest successful login",
    "mins_since_out": f"the minutes since this account's latest earlier outgoing payment ({OUT.split('(')[1]}",
    "mins_since_reset": "the minutes since the customer's latest password reset",
    "mins_since_sim_swap": "the minutes since the customer's latest SIM swap",
    "new_device": "the new device from the customer's latest device change",
    "out_new_sum_90m": "the sum of amounts in earlier transfers to new payees from the same account in the 90 minutes before this event",
    "payers_60m": "the number of different sender accounts in earlier transfers to the same payee account in the 60 minutes before this event",
    "senders_15m": "the number of different sender accounts in transfers to the same payee account in the 15 minutes before this event, including this event",
    "senders_to_cp_60m": "the number of different sender accounts in transfers to the same payee account in the 60 minutes before this event, including this event",
    "small_card_10m": "the number of earlier card payments of 100 Taka or less on the same card in the 10 minutes before this event",
    "tr_max_60m": "the largest amount of an earlier transfer from the same account in the 60 minutes before this event",
}
for name, window in (("card_cnt_5m", 5), ("card_count_10m", 10), ("card_txn_15m", 15), ("card_30m", 30)):
    PHRASES[name] = f"the number of earlier card payments on the same card in the {window} minutes before this event"
for name, window, scope in (("card_max_120m", 120, "including this event"), ("card_max_30m", 30, "excluding this event")):
    PHRASES[name] = f"the largest amount among card payments on the same card in the {window} minutes before this event, {scope}"
for window in (20, 25, 30, 45, 60):
    name = "failed_25m" if window == 25 else f"failed_logins_{window}m"
    PHRASES[name] = f"the number of earlier failed logins by the same customer in the {window} minutes before this event"
for window in (10, 15, 20, 25, 30, 60):
    name = "out_cnt_60m" if window == 60 else f"out_count_{window}m"
    PHRASES[name] = f"the number of earlier {OUT} from the same account in the {window} minutes before this event"
for window in (15, 30, 60, 90):
    PHRASES[f"out_sum_{window}m"] = f"the sum of amounts in earlier {OUT} from the same account in the {window} minutes before this event"
PHRASES["out_sum_30m_inc"] = f"the sum of amounts in {OUT} from the same account in the 30 minutes before this event, including this event"


def feature_case(name):
    key, kinds, window, *operation = FEATURES[name]
    previous = kinds[0]
    current = "TRANSFER"
    if key == "card_id":
        current = "CARD_TXN"
    if name == "agents_90m":
        current = "MFS_CASHOUT"
    target = (window or 10) * 60 + 50
    start = 50
    s = Scenario(name, balances=(1000000,) * 3)
    for seq, offset in enumerate((-1, 0, 1), 2):
        fields = {"received_at": ts(target + 100 - seq)}
        if name == "mins_since_login":
            fields["success"] = True
        if previous == "TRANSFER" and name in ("last_memo", "last_out_memo") and offset < 1:
            fields["memo"] = "first"
        # Put disqualifying rows inside the window so a dropped filter changes the fact.
        amount = (30000 if offset == -1 else 10000) if name == "dev_big_60m" else (99 if offset == -1 else 50)
        if name == "small_card_10m":
            amount = {-1: 99, 0: 100, 1: 101}[offset]
        if name == "out_new_sum_90m" and offset == 1:
            fields["counterparty"] = {"account_id": "X-2", "bank": "Bank", "name": "Payee", "first_seen": "2026-12-09"}
        s.add(event(seq, previous, start + offset, amount=amount, **fields))
    if key != "counterparty.account_id":
        fields = {}
        if key == "device_id":
            fields["device_id"] = "D-other"
        s.add(event(5, previous, start + 2, n=2, amount=10000, **fields))
    else:
        s.add(event(5, previous, start + 2, n=2, amount=10000))
    target_kind = operation[0] if operation else "count"
    if target_kind == "latest":
        ast = leaf("f." + name, "is_missing")
    elif name == "dev_big_60m":
        # The threshold 10000 occurs in the description as well as in the evaluated history.
        ast = leaf("f." + name, "gte", 2)
    else:
        ast = leaf("f." + name, "gte", 1)
    ast["phrase"] = PHRASES[name]
    extras = []
    if name in ("dev_fail_30m", "dev_people_60m"):
        extras.append(event(6, "LOGIN", start + 3, n=2, success=False))
        extras.append(event(7, "LOGIN", start + 4, device_id="D-other", success=False))
    if name.startswith("failed_") or name == "mins_since_fail":
        extras.append(event(6, "LOGIN", start + 3, success=True))
    if name == "mins_since_login":
        extras.append(event(6, "LOGIN", start + 3, success=False))
    if name == "dev_big_60m":
        extras.append(event(6, "TRANSFER", start + 3, amount=9999))
        extras.append(event(7, "MFS_CASHOUT", start + 4, amount=10000, device_id="D-1"))
    if name == "cust_amt_60m":
        extras.append(event(6, "LOGIN", start + 3, amount=500))
    if name == "last_out_memo":
        extras.append(event(6, "MFS_CASHOUT", start + 3, memo="cash-out memo"))
    for row in extras:
        s.add(row)
    update = 6 + len(extras)
    s.update(update, ruleset(rule(ast)), target - 2)
    actor = 3 if key == "counterparty.account_id" else 1
    s.add(
        event(
            update + 1,
            current,
            target,
            n=actor,
            amount=51,
            received_at=ts(target + 1),
            **({"agent_id": "Agent-2"} if current == "MFS_CASHOUT" else {}),
        )
    )
    # Probe absence on a non-card/non-transfer event as well as the applicable value.
    s.add(event(update + 2, "BILL_PAY", target + 1, n=3))
    return s.end(update + 3, target + 2)
