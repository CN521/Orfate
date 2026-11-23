import hmac
import logging
import os
from ipaddress import ip_address
from uuid import uuid4

from psycopg import Error as DatabaseError
from redis.exceptions import RedisError

from app.core.errors import ApiError
from app.storefront.accounts import connect
from app.storefront.readings import rate_cache

logger = logging.getLogger(__name__)
WINDOW = """
local t = redis.call('TIME')
local now = t[1] * 1000000 + t[2]
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE',KEYS[1],'-inf',now-window*1000000)
if redis.call('ZCARD',KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD',KEYS[1],now,ARGV[3])
redis.call('EXPIRE',KEYS[1],window)
return 1
"""
PIECE_RESULT = """
if redis.call('EXISTS',KEYS[2]) ~= 0 then return 0 end
if ARGV[1] == 'success' then return 1 end
local t = redis.call('TIME')
local now = t[1] * 1000000 + t[2]
redis.call('ZREMRANGEBYSCORE',KEYS[1],'-inf',now-3600000000)
redis.call('ZADD',KEYS[1],now,ARGV[2])
redis.call('EXPIRE',KEYS[1],3600)
if redis.call('ZCARD',KEYS[1]) >= 5 then
    redis.call('SET',KEYS[2],'1','EX',3600)
    redis.call('DEL',KEYS[1])
end
return 1
"""
METRICS = """
local t = redis.call('TIME')
local key = KEYS[1] .. ':' .. math.floor(tonumber(t[1])/300)
redis.call('HINCRBY',key,ARGV[1],1)
local total = redis.call('HINCRBY',key,'total',1)
if total == 1 then redis.call('EXPIRE',key,600) end
local successes = tonumber(redis.call('HGET',key,'verified') or '0')
return total >= tonumber(ARGV[2]) and
       (total-successes)*100 >= tonumber(ARGV[3])*total
"""


def remote_address(request):
    try:
        address = ip_address(request.client.host) if request.client else None
    except ValueError:
        address = None
    return str(getattr(address, "ipv4_mapped", None) or address or "unknown")


def metrics_thresholds():
    try:
        minimum = int(os.environ.get("ORFATE_VERIFY_ALERT_MIN_ATTEMPTS", "50"))
        percent = int(os.environ.get("ORFATE_VERIFY_ALERT_FAILURE_PERCENT", "80"))
        if minimum < 1 or not 1 <= percent <= 100:
            raise ValueError
    except ValueError as error:
        raise ApiError("service_paused") from error
    return minimum, percent


class VerifyLimits:
    def __init__(self, key):
        url = os.environ.get("ORFATE_CELERY_BROKER_URL")
        if not url:
            raise ApiError("service_paused")
        self.cache = rate_cache(url)
        self.key = key
        self.minimum, self.percent = metrics_thresholds()

    def call(self, command, *values):
        try:
            return command(*values)
        except RedisError as error:
            raise ApiError("service_paused") from error

    def key_for(self, kind, value):
        digest = hmac.digest(self.key, f"{kind}:{value}".encode(), "sha256").hex()
        return f"orfate:verify:{kind}:{digest}"

    def check_ip(self, request):
        key = self.key_for("ip", remote_address(request))
        return bool(self.call(self.cache.eval, WINDOW, 1, key, 60, 10, uuid4().hex))

    def locked(self, piece):
        suffix = self.key_for("piece", piece) + ":locked"
        return bool(self.call(self.cache.exists, suffix))

    def outcome(self, piece, *, success):
        key = self.key_for("piece", piece)
        return bool(
            self.call(
                self.cache.eval,
                PIECE_RESULT,
                2,
                key + ":failed",
                key + ":locked",
                "success" if success else "failure",
                uuid4().hex,
            )
        )

    def record(self, outcome):
        # Aggregates contain outcome counts only.
        try:
            abnormal = self.cache.eval(
                METRICS,
                1,
                self.key_for("metrics", "site"),
                outcome,
                self.minimum,
                self.percent,
            )
            if abnormal and self.cache.set(
                self.key_for("metrics", "alert-check"), "1", nx=True, ex=60
            ):
                with connect() as db:
                    db.execute("SELECT storefront_verification_alert()")
        except (RedisError, DatabaseError, ApiError):
            logger.exception("verification.metrics_failed")
