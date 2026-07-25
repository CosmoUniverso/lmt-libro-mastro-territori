from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.router import router as api_router
from app.bootstrap import seed_defaults
from app.config import get_settings, validate_runtime_settings
from app.db import SessionLocal, create_schema
from app.middleware import add_security_headers
from app.web.router import router as web_router

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_settings(settings)
    if settings.auto_create_schema:
        create_schema()
    with SessionLocal() as db:
        seed_defaults(db)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    https_only=settings.session_https_only,
    same_site="lax",
    max_age=settings.session_max_age_seconds,
)
if settings.allowed_host_list != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    return await add_security_headers(request, call_next, settings=settings)


app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(api_router)
app.include_router(web_router)
