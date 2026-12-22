"""Coordinate web, API and worker writers across processes on the control database."""
from contextlib import contextmanager
from hashlib import blake2b
from threading import Lock
from time import monotonic, sleep

from anyio import CancelScope
from fastapi import HTTPException, Request
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import get_settings
from app.tenancy import resolve_request_congregation


LOCAL_SCOPE = "local"
GLOBAL_SCOPE = "global"
_settings = get_settings()
_database_url = _settings.control_database_url if _settings.multi_tenant_enabled else _settings.database_url
_postgres = not _database_url.startswith("sqlite")
_locks = create_engine(_database_url, poolclass=NullPool, connect_args={"connect_timeout": 3}) if _postgres else None
_sqlite = Lock()


class WriterBusy(Exception):
    pass


def _key(scope):
    return int.from_bytes(blake2b(scope.encode(), digest_size=8, person=b"LMT-writer").digest(), "big", signed=True)


@contextmanager
def writer_scope(scope, wait=8):
    if _locks is None:
        if not _sqlite.acquire(timeout=wait):
            raise WriterBusy
        try:
            yield
        finally:
            _sqlite.release()
        return

    deadline = monotonic() + wait
    with _locks.begin() as connection:
        keys = [(_key(GLOBAL_SCOPE), scope != GLOBAL_SCOPE)]
        if scope != GLOBAL_SCOPE:
            keys.append((_key(scope), False))
        for key, shared in keys:
            function = "pg_try_advisory_xact_lock_shared" if shared else "pg_try_advisory_xact_lock"
            while not connection.scalar(text(f"SELECT {function}(:key)"), {"key": key}):
                if monotonic() >= deadline:
                    raise WriterBusy
                sleep(.06)
        yield


_SESSION_ONLY = {"/login", "/logout", "/account/select-congregation"}


def request_scope(request):
    path = request.url.path
    if request.method not in {"POST", "PUT", "DELETE", "PATCH"}:
        return None
    if path in _SESSION_ONLY or path.startswith("/sync/"):
        return None
    if path.startswith(("/general-admin/", "/api/v1/general/")) or path in {"/account", "/account/change-required-password"}:
        return GLOBAL_SCOPE
    if not _settings.multi_tenant_enabled:
        return LOCAL_SCOPE
    tenant = resolve_request_congregation(request)
    return tenant.id if tenant else None


class SequentialWrites(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method not in {"POST", "PUT", "DELETE", "PATCH"}:
            return await call_next(request)
        try:
            scope = await run_in_threadpool(request_scope, request)
        except HTTPException as error:
            return JSONResponse({"detail": error.detail}, status_code=error.status_code)
        if scope is None:
            return await call_next(request)
        writer = writer_scope(scope)
        try:
            await run_in_threadpool(writer.__enter__)
        except WriterBusy:
            return JSONResponse({"detail": "Sportello occupato. Riprova tra pochi secondi."},
                                status_code=503, headers={"Retry-After": "2"})
        try:
            return await call_next(request)
        finally:
            with CancelScope(shield=True):
                await run_in_threadpool(writer.__exit__, None, None, None)
