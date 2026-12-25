import base64
import os
import secrets
from backend import visitors
from fastapi.responses import JSONResponse
from pathlib import Path
from fastapi.responses import HTMLResponse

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

@app.get("/privacy", response_class=HTMLResponse)
async def privacy():
    return HTMLResponse("""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport"
          content="width=device-width, initial-scale=1.0">
    <title>Privacy & Usage | RouteLab</title>
    <style>
        * {
            box-sizing: border-box;
        }

        body {
            margin: 0;
            background: #ffffff;
            color: #242927;
            font-family: Inter, -apple-system,
                         BlinkMacSystemFont, sans-serif;
            font-size: 15px;
            line-height: 1.75;
        }

        header {
            border-bottom: 1px solid #dce0df;
            padding: 14px 28px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .brand {
            font-size: 21px;
            font-weight: 650;
            letter-spacing: -0.5px;
            color: #10664f;
            text-decoration: none;
        }

        main {
            max-width: 780px;
            margin: 56px auto 80px;
            padding: 0 28px;
        }

        h1 {
            font-size: 32px;
            font-weight: 600;
            letter-spacing: -1px;
            margin-bottom: 8px;
            line-height: 1.3;
        }

        h2 {
            font-size: 18px;
            font-weight: 600;
            margin-top: 32px;
            margin-bottom: 8px;
        }

        p {
            margin: 8px 0 16px;
        }

        .subtitle {
            color: #737373;
            font-size: 14px;
        }

        a {
            color: #10664f;
            text-underline-offset: 3px;
        }

        footer {
            border-top: 1px solid #dce0df;
            padding: 20px 28px;
            color: #737373;
            font-size: 13px;
        }

        @media (max-width: 600px) {
            main {
                margin-top: 30px;
                padding: 0 20px;
            }

            h1 {
                font-size: 27px;
            }
        }
    </style>
</head>
<body>
    <header>
        <a class="brand" href="/">RouteLab</a>
        <a href="/">Back to planner</a>
    </header>

    <main>
        <h1>Privacy &amp; Usage</h1>
        <p class="subtitle">
            Information about using the RouteLab service.
        </p>

        <h2>01. About RouteLab</h2>
        <p>
            RouteLab is an independent, experimental road
            cycling route planner that uses mathematical
            optimization to generate routes based on user
            preferences.
        </p>

        <h2>02. Location data</h2>
        <p>
            Location and address inputs are processed to
            generate cycling routes and may be transmitted
            to third-party routing and geocoding providers.
            Search results are temporarily retained in
            server memory.
        </p>
        <p>
            Saved rides and preferences may be stored
            locally in your browser.
        </p>

        <h2>03. Cookies and usage accounting</h2>
        <p>
            RouteLab uses a temporary browser cookie to
            associate searches with individual browser
            sessions. Usage counters are stored separately
            to enforce request limits and protect the
            availability of the service.
        </p>

        <h2>04. Service availability</h2>
        <p>
            RouteLab is provided free of charge, subject
            to shared API quotas and computational limits.
            Visitors may be limited to three route searches
            and thirty address lookups per hour.
            Availability is not guaranteed.
        </p>

        <h2>05. Third-party services</h2>
        <p>
            RouteLab uses external routing, mapping,
            hosting and database services. These providers
            may process connection information and other
            data necessary to deliver their services.
        </p>
        <p>
            Routing and geocoding:
            <a href="https://openrouteservice.org/">
                openrouteservice
            </a>.
            Map data:
            <a href="https://www.openstreetmap.org/copyright">
                OpenStreetMap contributors
            </a>.
            Infrastructure:
            <a href="https://render.com/">Render</a>
            and
            <a href="https://upstash.com/">Upstash</a>.
            Map tiles:
            <a href="https://www.maptiler.com/">MapTiler</a>.
        </p>

        <h2>06. Routing limitations</h2>
        <p>
            Recommended routes, traffic exposure estimates,
            terrain classifications and journey durations
            are approximate. RouteLab does not guarantee
            road accessibility or cycling safety.
            Users should independently verify road
            conditions and follow applicable traffic laws.
        </p>

        <h2>07. Contact and source code</h2>
        <p>
            RouteLab was developed by Ashish Sharma.
            The source code and mathematical methodology
            are available on
            <a href="https://github.com/ashsharma1256/RouteLab">
                GitHub
            </a>.
            Contact information is available on
            <a href="https://ashishsharma.net">
                my personal website
            </a>.
        </p>
    </main>

    <footer>
        RouteLab &middot; An independent cycling
        route optimization project
    </footer>
</body>
</html>
""")

app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1]
        / "frontend" / "dist",
        html=True,
    ),
    name="frontend",
)