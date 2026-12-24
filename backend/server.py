"""Local FastAPI entry point. Run a single Uvicorn worker on loopback."""
import os
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.geocoding import Geocoder, LookupFailure
from backend.jobs import Searches
from backend.models import Location, PlaceQuery, Places, Results, SearchRequest, SearchStatus
from backend import visitors
from starlette.concurrency import run_in_threadpool


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.searches = Searches()
    app.state.geocoder = Geocoder()
    try:
        yield
    finally:
        app.state.searches.close()


app = FastAPI(title="Local road cycling routes", version="0.4.0", lifespan=lifespan,
              description="Search locally using ORS. Traffic estimates do not establish safety.")
UI_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
app.add_middleware(CORSMiddleware, allow_origins=UI_ORIGINS,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])
hosts = ["localhost", "127.0.0.1", "testserver"]

for host in (
    os.getenv("RENDER_EXTERNAL_HOSTNAME"),
    os.getenv("ROUTELAB_DOMAIN"),
):
    if host:
        hosts.append(host)
        UI_ORIGINS.append("https://" + host)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=hosts,
)


@app.middleware("http")
async def local_only(request: Request, call_next):
    # CORS alone does not prevent a cross-origin request from reaching a handler.
    origin = request.headers.get("origin")
    if request.method in {"POST", "DELETE"} and origin is not None:
        if origin not in UI_ORIGINS and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Origin not allowed."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    # Exclude input values and exception context, including any accidentally pasted secrets.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": ["body"] if e["type"] == "extra_forbidden" else list(e["loc"]), "type": e["type"], "msg": e["msg"]} for e in exc.errors()
    ]})


@app.get("/health")
async def health() -> dict[str, str]:
    """Check local responsiveness without calling ORS."""
    return {"status": "ok"}


@app.post("/searches", status_code=202)
async def submit(body: SearchRequest, request: Request) -> SearchStatus:
    await run_in_threadpool(
        visitors.enforce, request, "search"
    )

    try:
        return app.state.searches.submit(
            body,
            owner=visitors.visitor_id(request),
        )
    except OverflowError:
        raise HTTPException(
            429, "Search service busy. Try again later."
        ) from None


def inspect_search(job_id, request, cancel=False):
    try:
        return app.state.searches.inspect(
            job_id,
            cancel=cancel,
            owner=visitors.visitor_id(request),
        )
    except KeyError:
        raise HTTPException(
            404, "Unknown or expired search."
        ) from None


@app.get("/searches/{job_id}")
async def status(job_id: UUID, request: Request) -> SearchStatus:
    return inspect_search(job_id, request)[0]


@app.get("/searches/{job_id}/results")
async def results(job_id: UUID, request: Request) -> Results:
    result = inspect_search(job_id, request)[1]

    if result is None:
        raise HTTPException(409, "Search still in progress.")

    return result


@app.delete("/searches/{job_id}")
async def cancel(job_id: UUID, request: Request) -> SearchStatus:
    return inspect_search(
        job_id, request, cancel=True
    )[0]


@app.post("/geocode")
def geocode(body: PlaceQuery, request: Request) -> Places:
    """Look up an address or place. One separate live lookup, independent of ride budgets."""
    visitors.enforce(request, "geocode")
    try:
        return app.state.geocoder.lookup(body.query)
    except LookupFailure as exc:
        raise HTTPException(exc.status, "Place lookup unavailable. Check quota or try later.") from None


@app.post("/reverse")
def reverse(body: Location, request: Request) -> Places:
    """Optional nearest address, charged to the shared geocoding allowance."""
    visitors.enforce(request, "geocode")
    try:
        return app.state.geocoder.reverse(body.longitude, body.latitude)
    except LookupFailure as exc:
        raise HTTPException(exc.status, "Address lookup unavailable.") from None
