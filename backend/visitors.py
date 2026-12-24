import hashlib
import hmac
import os
import secrets

from backend import usage
from fastapi import HTTPException


COOKIE_NAME = "routelab_visitor"


def enabled():
    return usage.enabled()


def visitor_id(request):
    return getattr(request.state, "visitor_id", None)


def new_visitor():
    return secrets.token_urlsafe(32)


def enforce(request, category):
    if not enabled():
        return

    visitor = visitor_id(request)

    if not visitor:
        raise HTTPException(403, "Visitor session unavailable.")

    secret = os.environ["ROUTELAB_VISITOR_SECRET"]

    identity = hmac.new(
        secret.encode(),
        visitor.encode(),
        hashlib.sha256,
    ).hexdigest()

    limit = 3 if category == "search" else 30

    try:
        allowed = usage.consume(
            f"visitor:{identity}:{category}",
            limit,
            3600,
        )
    except ValueError:
        raise HTTPException(
            503, "Usage accounting unavailable."
        ) from None

    if not allowed:
        raise HTTPException(
            429, "Hourly usage limit reached. Try again later."
        )