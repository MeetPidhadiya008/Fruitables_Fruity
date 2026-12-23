"""High-concurrency database admission control and transient retry helpers."""

from contextlib import contextmanager
import os
import random
import threading
import time

from django.db import InterfaceError, InternalError, OperationalError, close_old_connections, connection
from django.http import JsonResponse

_PG_ERROR_MODULES = []
for _mod_name in ("psycopg.errors", "psycopg2.errors"):
    try:  # pragma: no cover - optional driver variant
        _PG_ERROR_MODULES.append(__import__(_mod_name, fromlist=["DeadlockDetected"]))
    except ImportError:
        pass


class QueueBusyError(Exception):
    """Raised when concurrent checkout requests saturate the DB admission window."""


_SEMAPHORE_LOCK = threading.Lock()
_CHECKOUT_SEMAPHORE = None
_CHECKOUT_SEMAPHORE_LIMIT = None


def _env_int(name, default, minimum=1):
    try:
        return max(minimum, int(os.environ.get(name, str(default))))
    except (TypeError, ValueError):
        return max(minimum, default)


def _env_float(name, default, minimum=0.01):
    try:
        return max(minimum, float(os.environ.get(name, str(default))))
    except (TypeError, ValueError):
        return max(minimum, default)


def get_checkout_max_concurrency():
    return _env_int("DB_MAX_CONCURRENT_CHECKOUTS", 64, minimum=1)


def _get_checkout_semaphore(limit=None):
    global _CHECKOUT_SEMAPHORE, _CHECKOUT_SEMAPHORE_LIMIT
    target_limit = max(1, int(limit)) if limit is not None else get_checkout_max_concurrency()
    with _SEMAPHORE_LOCK:
        if _CHECKOUT_SEMAPHORE is None or _CHECKOUT_SEMAPHORE_LIMIT != target_limit:
            _CHECKOUT_SEMAPHORE = threading.BoundedSemaphore(target_limit)
            _CHECKOUT_SEMAPHORE_LIMIT = target_limit
        return _CHECKOUT_SEMAPHORE


@contextmanager
def admit_checkout(timeout=None, limit=None):
    """Bound simultaneous write-heavy checkout transactions below PostgreSQL max_connections."""
    wait_seconds = _env_float("CHECKOUT_QUEUE_WAIT_SECONDS", 12.0, minimum=0.01) if timeout is None else max(0.0, float(timeout))
    sem = _get_checkout_semaphore(limit=limit)
    acquired = sem.acquire(timeout=wait_seconds)
    if not acquired:
        raise QueueBusyError("High traffic right now. Retrying your order automatically.")
    try:
        yield
    finally:
        sem.release()


def is_transient_db_error(exc):
    """Return True if exc is a retryable deadlock, lock/serialization conflict, or dropped connection."""
    cause = getattr(exc, "__cause__", None) or exc
    for mod in _PG_ERROR_MODULES:
        transient_pg = tuple(
            cls
            for cls in (
                getattr(mod, "DeadlockDetected", None),
                getattr(mod, "SerializationFailure", None),
                getattr(mod, "LockNotAvailable", None),
                getattr(mod, "TooManyConnections", None),
                getattr(mod, "ConnectionException", None),
                getattr(mod, "AdminShutdown", None),
            )
            if cls is not None
        )
        if transient_pg and isinstance(cause, transient_pg):
            return True

    if isinstance(exc, (OperationalError, InterfaceError, InternalError)):
        msg = str(exc).lower()
        retry_markers = (
            "deadlock",
            "could not serialize",
            "lock timeout",
            "locknotavailable",
            "too many clients",
            "connection",
            "closed",
            "reset by peer",
            "broken pipe",
            "database is locked",
        )
        return any(marker in msg for marker in retry_markers)
    return False


def run_with_db_retry(fn, max_attempts=4, base_delay=0.025, max_delay=0.35):
    """Execute fn() with bounded exponential backoff on transient database errors."""
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            if attempt >= attempts - 1 or not is_transient_db_error(exc):
                raise
            # Only close stale/broken connections outside caller-managed atomic blocks.
            if not connection.in_atomic_block:
                try:
                    connection.close_if_unusable_or_obsolete()
                except Exception:
                    pass
                msg = str(exc).lower()
                if any(tok in msg for tok in ("connection", "closed", "too many clients", "broken pipe")):
                    try:
                        connection.close()
                    except Exception:
                        pass
                close_old_connections()
            sleep_for = min(max_delay, base_delay * (2 ** attempt)) + random.uniform(0.0, 0.025)
            time.sleep(sleep_for)


def busy_json_response(message=None, retry_after=2):
    """Return a clean 503 JSON response instead of crashing when DB admission queue saturates."""
    resp = JsonResponse(
        {
            "status": "busy",
            "error": message or "Server is handling a surge of orders right now. Please try again in a moment.",
            "retry_after": int(retry_after),
        },
        status=503,
    )
    resp["Retry-After"] = str(int(retry_after))
    return resp
