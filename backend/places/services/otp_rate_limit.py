from ipaddress import ip_address

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import salted_hmac


def _cache_key(kind, value):
    digest = salted_hmac(
        f"places.otp_rate_limit.{kind}",
        value,
        secret=settings.SECRET_KEY,
        algorithm="sha256",
    ).hexdigest()
    return f"places:otp:{kind}:{digest}"


def _consume_attempt(key, limit, window_seconds):
    if cache.add(key, 1, timeout=window_seconds):
        return True

    try:
        count = cache.incr(key)
    except ValueError:
        if cache.add(key, 1, timeout=window_seconds):
            return True
        count = cache.incr(key)

    return count <= limit


def _client_ip(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "").strip()
    candidate = (
        forwarded_for.split(",")[-1].strip()
        if forwarded_for
        else request.META.get("REMOTE_ADDR", "")
    )
    try:
        return str(ip_address(candidate))
    except ValueError:
        return "unknown"


def otp_send_rate_limited(request, email):
    email_allowed = _consume_attempt(
        _cache_key("email", email.strip().casefold()),
        limit=3,
        window_seconds=15 * 60,
    )
    ip_allowed = _consume_attempt(
        _cache_key("ip", _client_ip(request)),
        limit=10,
        window_seconds=60 * 60,
    )
    return not (email_allowed and ip_allowed)
