import hashlib
import unicodedata

from django.core.cache import cache

MAX_LOGIN_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60
LOGIN_CACHE_KEY_PREFIX = "login_failures:"


def get_client_ip(request) -> str:
    return request.META.get("REMOTE_ADDR", "")


def _login_failure_cache_key(username: str, ip: str) -> str:
    normalized_username = unicodedata.normalize("NFKC", username).strip().lower()
    raw = f"{normalized_username}|{ip}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return f"{LOGIN_CACHE_KEY_PREFIX}{digest}"


def is_login_blocked(username: str, ip: str) -> bool:
    if not username.strip():
        return False
    key = _login_failure_cache_key(username, ip)
    return cache.get(key, 0) >= MAX_LOGIN_ATTEMPTS


def record_login_failure(username: str, ip: str) -> int:
    key = _login_failure_cache_key(username, ip)
    if cache.add(key, 1, timeout=LOGIN_LOCKOUT_SECONDS):
        return 1
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=LOGIN_LOCKOUT_SECONDS)
        return 1
    if count >= MAX_LOGIN_ATTEMPTS:
        cache.set(key, count, timeout=LOGIN_LOCKOUT_SECONDS)
    return count


def reset_login_failures(username: str, ip: str) -> None:
    if not username.strip():
        return
    key = _login_failure_cache_key(username, ip)
    cache.delete(key)
