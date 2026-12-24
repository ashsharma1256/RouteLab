import base64
import os
import secrets
from backend import visitors
from fastapi.responses import JSONResponse
from pathlib import Path

from fastapi import Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from backend.server import app


password = os.environ.get("ROUTELAB_PASSWORD", "")

if len(password) < 16:
    raise RuntimeError(
        "Set ROUTELAB_PASSWORD to at least 16 characters."
    )

if not os.environ.get("ORS_API_KEY", "").strip():
    raise RuntimeError("Set ORS_API_KEY.")

expected = b"Basic " + base64.b64encode(
    ("routelab:" + password).encode()
)


@app.middleware("http")
async def require_password(request: Request, call_next):
    if request.url.path == "/health" and request.method == "GET":
        return await call_next(request)

    if os.getenv("ROUTELAB_PUBLIC") == "1":
        return await call_next(request)

    supplied = request.headers.get("authorization", "").encode()

    if not secrets.compare_digest(supplied, expected):
        return PlainTextResponse(
            "Authentication required",
            status_code=401,
            headers={
                "WWW-Authenticate":
                    'Basic realm="RouteLab", charset="UTF-8"',
                "Cache-Control": "no-store",
            },
        )

    return await call_next(request)

@app.middleware("http")
async def visitor_session(request: Request, call_next):
    if not visitors.enabled():
        return await call_next(request)

    visitor = request.cookies.get(visitors.COOKIE_NAME)

    if not visitor or len(visitor) != 43:
        visitor = visitors.new_visitor()

    request.state.visitor_id = visitor

    response = await call_next(request)

    response.set_cookie(
        key=visitors.COOKIE_NAME,
        value=visitor,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=86400,
    )

    return response

@app.get("/privacy")
async def privacy():
    return PlainTextResponse(
        "RouteLab is a free experimental cycling route planner.\n\n"
        "Location and address inputs are processed to generate "
        "routes and may be transmitted to HeiGIT routing and "
        "geocoding services.\n\n"
        "RouteLab uses a temporary browser cookie and Redis "
        "usage counters to limit excessive requests. "
        "Saved rides may be stored locally in your browser.\n\n"
        "Search results are temporarily held in server memory. "
        "Hosting and mapping providers may process connection "
        "information, including IP addresses.\n\n"
        "Routes and traffic estimates are approximate and "
        "do not constitute a safety assessment. Always follow "
        "local traffic laws and verify road conditions.\n\n"
        "Routing: HeiGIT / openrouteservice.\n"
        "Map data: OpenStreetMap contributors.\n"
    )

app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1]
        / "frontend" / "dist",
        html=True,
    ),
    name="frontend",
)