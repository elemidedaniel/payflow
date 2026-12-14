from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from .routes18 import router as router18
from . import migrate
from .backup import daily_backup
from .db import Base, engine
from .errors import BusinessError

STATIC = Path(__file__).resolve().parent.parent / "static"


def create_app() -> FastAPI:
    daily_backup()
    migrate.upgrade()
    from . import tenancy
    if tenancy.multi():
        tenancy.upgrade_all()
    app = FastAPI(title="PayFlow", docs_url=None, redoc_url=None)

    @app.exception_handler(BusinessError)
    async def _biz(_: Request, e: BusinessError):
        return JSONResponse({"detail": e.message, "code": e.code}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        field = ".".join(str(x) for x in first.get("loc", [])[1:]) or "the form"
        return JSONResponse({"detail": f"Please check {field}: {first.get('msg', 'invalid value')}.", "code": "invalid"}, status_code=422)

    app.include_router(router)
    app.include_router(router18)
    from .routes19 import router as router19
    app.include_router(router19)

    @app.get("/pay/{token}")
    def pay_page(token: str):
        return FileResponse(STATIC / "pay.html", headers={"cache-control": "no-cache"})

    @app.get("/privacy")
    def privacy_page():
        from fastapi.responses import HTMLResponse
        from . import legal
        return HTMLResponse(legal.page("privacy"), headers={"cache-control": "no-cache"})

    @app.get("/terms")
    def terms_page():
        from fastapi.responses import HTMLResponse
        from . import legal
        return HTMLResponse(legal.page("terms"), headers={"cache-control": "no-cache"})

    @app.get("/operator")
    def operator_page():
        return FileResponse(STATIC / "operator.html", headers={"cache-control": "no-cache"})

    @app.get("/_ask")
    def ask_certificate(domain: str = ""):
        from . import tenancy
        if not tenancy.may_get_certificate(domain):
            return JSONResponse({"ok": False}, status_code=404)
        return {"ok": True}

    @app.get("/healthz")
    def health():
        from sqlalchemy import text as _t
        from .db import engine as _e
        try:
            with _e.connect() as c:
                c.execute(_t("select 1"))
        except Exception:
            return JSONResponse({"ok": False}, status_code=503)   # an outside uptime monitor sees this and alerts you
        return {"ok": True}

    @app.middleware("http")
    async def find_business(request, call_next):
        from . import tenancy
        if request.url.path in ("/healthz", "/_ask"):
            request.state.tenant, request.state.root = None, False
            return await call_next(request)
        try:
            request.state.tenant, request.state.root = tenancy.resolve(request)
        except BusinessError as e:
            return JSONResponse({"detail": e.message, "code": e.code}, status_code=e.status)
        return await call_next(request)

    @app.middleware("http")
    async def secure_headers(request, call_next):
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "DENY")
        r.headers.setdefault("Referrer-Policy", "same-origin")
        r.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'")
        r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return r

    @app.middleware("http")
    async def no_stale_assets(request, call_next):
        resp = await call_next(request)
        if not request.url.path.startswith("/api/"):
            resp.headers["cache-control"] = "no-cache"
        return resp

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"cache-control": "no-cache"})

    app.mount("/", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
