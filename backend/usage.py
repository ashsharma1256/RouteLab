import os
import time
from functools import lru_cache
from uuid import uuid4

import redis


LIMITS = {
    "directions": 1500,
    "snap": 1500,
    "geocode": 750,
}

SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])

redis.call("ZREMRANGEBYSCORE", key, "-inf", now-window)

if redis.call("ZCARD", key) >= limit then
    return 0
end

redis.call("ZADD", key, now, ARGV[4])
redis.call("EXPIRE", key, window+60)
return 1
"""


@lru_cache(maxsize=1)
def client():
    return redis.Redis.from_url(
        os.environ["REDIS_URL"],
        socket_connect_timeout=3,
        socket_timeout=3,
        ssl_cert_reqs="required",
    )


def enabled():
    return (
        os.getenv("ROUTELAB_PUBLIC") == "1"
        or os.getenv("ROUTELAB_QUOTA_ENABLED") == "1"
    )


def consume(category, limit, window):
    try:
        result = client().eval(
            SCRIPT,
            1,
            f"routelab:v1:{category}",
            int(time.time()),
            window,
            limit,
            uuid4().hex,
        )
        return result == 1
    except (redis.RedisError, KeyError, ValueError):
        raise ValueError(
            "Usage accounting unavailable. Try again later."
        ) from None


def enforce(endpoint):
    if not enabled():
        return

    if not consume(endpoint, LIMITS[endpoint], 86400):
        raise ValueError(
            f"Public daily {endpoint} quota exhausted."
        )