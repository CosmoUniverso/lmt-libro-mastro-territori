from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse

from app.config import Settings


async def add_security_headers(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
    *,
    settings: Settings,
) -> Response:
    host = (request.url.hostname or "").lower()
    public = {item.strip().lower() for item in settings.public_hosts.split(",") if item.strip()}
    path = request.url.path
    diagnostics = path in {"/api/v1/health", "/sync/diagnostics", "/api/v1/general", "/general-admin"} or (
        path.startswith(("/api/v1/general/", "/general-admin/")))
    if host in public and diagnostics:
        response = PlainTextResponse("Risorsa non disponibile", status_code=404)
    elif settings.enforce_https and host not in {"localhost", "127.0.0.1"} and request.url.scheme != "https":
        if host in public and settings.public_base_url and request.method in {"GET", "HEAD"}:
            response = RedirectResponse(settings.public_base_url.rstrip("/") + "/", status_code=307)
        else:
            response = PlainTextResponse("HTTPS richiesto", status_code=400)
    else:
        response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    # Chromium sends Origin: null on form navigation from a no-referrer document.
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    )
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'; "
        "object-src 'none'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data: https://tile.openstreetmap.org; font-src 'self'; connect-src 'self'; worker-src 'self'",
    )
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
        response.headers.setdefault("Expires", "0")
    if settings.session_https_only:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response
