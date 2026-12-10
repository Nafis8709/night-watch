"""Builders and a small client. Tests run in process, or against BASE_URL when it is set."""

import asyncio
import os
import uuid

import httpx

BASE_URL = os.environ.get("BASE_URL")


def client():
    if BASE_URL:
        return httpx.AsyncClient(base_url=BASE_URL, timeout=20)
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=20
    )


def send_all(batches, stagger=0.02):
    """Send each batch concurrently, in the given order. Returns (event, status, body) in sending order."""

    async def go():
        sid = f"T-{uuid.uuid4().hex[:12]}"
        results = []
        async with client() as c:

            async def one(event, delay):
                await asyncio.sleep(delay)
                if isinstance(event, bytes):
                    r = await c.post("/decide", content=event)
                else:
                    r = await c.post("/decide", json=event)
                return event, r.status_code, r.json()

            for batch in batches:
                if isinstance(batch, (int, float)):
                    await asyncio.sleep(batch)
                    continue
                batch = [
                    e
                    if isinstance(e, bytes)
                    else {"session_id": sid}
                    | e
                    | {"session_id": e.get("session_id_raw", sid)}
                    for e in batch
                ]
                results += await asyncio.gather(
                    *(one(e, i * stagger) for i, e in enumerate(batch))
                )
        return results

    return asyncio.run(go())


def ts(minute, second=0):
    """Dhaka time `minute` minutes after 22:00."""
    total = 22 * 60 + minute
    day = 10 + total // 1440
    return f"2026-12-{day:02}T{total // 60 % 24:02}:{total % 60:02}:{second:02}+06:00"


def envelope(seq, kind, minute, **fields):
    return {
        "seq": seq,
        "type": kind,
        "ts": ts(minute),
        "received_at": ts(minute, 5),
    } | fields


def customer(n=1, **changes):
    return {
        "id": f"C-{n}",
        "segment": "GENERAL",
        "age_band": "26-35",
        "account_age_days": 900,
        "last_active_days": 1,
        "avg_monthly_out": 30000,
        "home_geo": "Rajshahi",
    } | changes


def ruleset(*rules, decision="APPROVE"):
    return {
        "version": "R-1",
        "default": {"decision": decision, "reason": "NONE"},
        "rules": [
            {"id": i, "priority": p, "enabled": True, "text": t} for i, p, t in rules
        ],
    }


def start(*rules, capacity=5, balances=(100000, 100000, 100000), gap=1500):
    accounts = [
        {"account_id": f"A-{n}", "customer_id": f"C-{n}", "balance": b}
        for n, b in enumerate(balances, 1)
    ]
    config = {
        "night_start": ts(0),
        "night_end": ts(360),
        "hold_capacity_per_hour": capacity,
        "gap_timeout_ms": gap,
        "accounts": accounts,
        "rules": ruleset(*rules),
    }
    return envelope(1, "SESSION_START", 0, config=config)


def transfer(
    seq,
    minute,
    amount,
    n=1,
    payee="X-9",
    rail="NPSB",
    first_seen="2026-01-05",
    **fields,
):
    return (
        envelope(
            seq,
            "TRANSFER",
            minute,
            customer=customer(n),
            account_id=f"A-{n}",
            amount=amount,
            rail=rail,
            device_id=f"D-{n}",
            geo="Rajshahi",
            counterparty={
                "account_id": payee,
                "bank": "Eastern Bank",
                "name": "Payee",
                "first_seen": first_seen,
            },
        )
        | fields
    )


def cashout(seq, minute, amount, n=1, **fields):
    return (
        envelope(
            seq,
            "MFS_CASHOUT",
            minute,
            customer=customer(n),
            account_id=f"A-{n}",
            amount=amount,
            agent_id="AG-1",
            geo="Dhaka",
        )
        | fields
    )


def card(seq, minute, amount, n=1, **fields):
    merchant = {"id": "M-1", "category": "GROCERY", "country": "BD"}
    return (
        envelope(
            seq,
            "CARD_TXN",
            minute,
            customer=customer(n),
            account_id=f"A-{n}",
            amount=amount,
            card_id=f"K-{n}",
            merchant=merchant,
            entry_mode="POS",
        )
        | fields
    )


def verdict(seq, minute, ref, outcome):
    return envelope(seq, "ANALYST_VERDICT", minute, ref_seq=ref, verdict=outcome)
