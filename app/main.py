from contextlib import asynccontextmanager
from pathlib import Path
from anyio import to_thread

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.api.general import router as general_api_router
from app.api.router import router as api_router
from app.bootstrap import seed_defaults
from app.config import get_settings, validate_runtime_settings
from app.control_db import create_control_schema
from app.db import SessionLocal, create_schema
from app.middleware import add_security_headers
from app.ingress import proxy_ips
from app.services.operation_queue import QueueWorker
from app.services.write_coordinator import SequentialWrites
from app.web.general_admin import router as general_admin_router
from app.web.router import router as web_router
from app.web.territory_manager import router as territory_manager_router
from app.web.legacy_v2_admin import router as legacy_v2_admin_router
from app.web.sync import router as sync_router

settings = get_settings()


@asynccontextmanager
async def lifespan(application: FastAPI):
    validate_runtime_settings(settings)
    if settings.multi_tenant_enabled:
        create_control_schema()
    else:
        if settings.auto_create_schema:
            create_schema()
        with SessionLocal() as db:
            seed_defaults(db)
    worker = QueueWorker()
    application.state.queue_worker = worker
    worker.start()
    try:
        yield
    finally:
        await to_thread.run_sync(worker.stop)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(SequentialWrites)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    https_only=settings.session_https_only,
    same_site="lax",
    max_age=settings.session_max_age_seconds,
)
if settings.allowed_host_list != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list, www_redirect=False)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    return await add_security_headers(request, call_next, settings=settings)


if settings.trusted_proxy_ips:
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=proxy_ips(settings.trusted_proxy_ips))




def custom_openapi() -> dict:
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "API REST v1 di LMT. Tutti gli endpoint protetti richiedono un token Bearer LMT. "
            "I ruoli richiesti sono indicati tramite x-required-roles e nella descrizione delle operazioni."
        ),
        routes=app.routes,
    )
    schema["info"]["x-api-version"] = "v1"
    schema["externalDocs"] = {"description": "Pagina API e integrazioni", "url": "/api-integrations"}

    all_roles = ["congregation_admin", "territory_department", "operator", "viewer"]
    public_paths = {"/api/v1/health", "/api/v1/version", "/api/v1/update-status"}
    for path, path_item in schema.get("paths", {}).items():
        for method, operation in path_item.items():
            if method not in {"get", "post", "put", "patch", "delete"} or not isinstance(operation, dict):
                continue
            if path in public_paths:
                operation["x-required-roles"] = []
                continue
            operation.setdefault("x-required-roles", all_roles)
            responses = operation.setdefault("responses", {})
            responses.setdefault("401", {"description": "Token Bearer assente o non valido"})
            responses.setdefault("403", {"description": "Ruolo insufficiente"})
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


@app.get("/api/docs", include_in_schema=False)
def local_api_docs():
    return FileResponse(Path(__file__).parent / "templates" / "api_docs.html", media_type="text/html; charset=utf-8")


@app.get("/api/redoc", include_in_schema=False)
def api_redoc_redirect():
    return RedirectResponse("/api/docs", status_code=307)


@app.get("/service-worker.js", include_in_schema=False)
def service_worker():
    return FileResponse(Path(__file__).parent / "static" / "service-worker.js",
                        media_type="application/javascript", headers={"Cache-Control": "no-cache"})

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
# I vecchi endpoint del generatore non fanno più parte del prodotto LMT.
# Il codice di compatibilità rimane disponibile internamente per leggere i vecchi cataloghi.
api_router.routes[:] = [route for route in api_router.routes
                        if not route.path.startswith("/api/v1/generator")]
web_router.routes[:] = [route for route in web_router.routes
                        if not route.path.startswith("/generator")]
app.include_router(api_router)
app.include_router(general_api_router)
app.include_router(general_admin_router)
app.include_router(territory_manager_router)
app.include_router(legacy_v2_admin_router)
app.include_router(sync_router)
app.include_router(web_router)
