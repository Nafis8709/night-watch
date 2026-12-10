"""HTTP layer: GET /health and POST /decide."""

import json

from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from app.compiler import compile_ruleset
from app.night import Night
from app.validation import ApiError, parse, validate

nights = {}


async def health(request):
    return JSONResponse({"status": "ok"})


async def decide(request):
    try:
        data = parse(await request.body())
        event, night = validate(data, nights.get)
        if night is None:
            night = nights[event["session_id"]] = Night(event["config"], compile_ruleset)
        # A duplicate may differ in received_at only (SPEC A3). JSON text keeps 1, 1.0 and true apart.
        payload = json.dumps({k: v for k, v in data.items() if k != "received_at"}, sort_keys=True)
        status, body = await night.submit(payload, event)
    except ApiError as e:
        status, body = e.status, {"error": e.code}
    # ASCII escapes, because a memo may hold characters that UTF-8 cannot encode.
    return Response(json.dumps(body), status, media_type="application/json")


app = Starlette(routes=[Route("/health", health), Route("/decide", decide, methods=["POST"])])
