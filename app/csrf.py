import secrets

from fastapi import HTTPException, Request, status
from urllib.parse import urlsplit

_SESSION_KEY = "csrf_token"


def ensure_csrf_token(request: Request) -> str:
    token = request.session.get(_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        request.session[_SESSION_KEY] = token
    return token


def validate_csrf_token(request: Request, submitted: str | None) -> None:
    origin = request.headers.get("origin")
    if origin is not None:
        try:
            source = urlsplit(origin)
            default_port = 443 if request.url.scheme == "https" else 80
            same_site = (source.scheme == request.url.scheme and source.hostname == request.url.hostname
                         and source.username is None and not source.path and not source.query and not source.fragment
                         and (source.port or default_port) == (request.url.port or default_port))
        except ValueError:
            same_site = False
        if not same_site:
            raise HTTPException(status_code=403, detail="Origine del modulo non autorizzata")
    expected = request.session.get(_SESSION_KEY)
    if not expected or not submitted or not secrets.compare_digest(expected, submitted):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token CSRF non valido")
