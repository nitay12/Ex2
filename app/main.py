"""Application factory. ``create_app`` wires settings, storage, clock and
adapters so tests can inject a fresh database, a fake clock and fake adapters."""
from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .adapters.llm import LLM, OpenAICompatibleLLM
from .adapters.transcription import OpenAICompatibleTranscriber, Transcriber
from .clock import Clock
from .config import Settings, register_local_bin
from .context import Ctx
from .db import Database
from .media import FFmpegMediaProcessor, MediaProcessor
from .routes import checkin, export, homework, interact, lessons, projector, report
from .vision import PersonDetector, YOLOPersonDetector

STATIC = Path(__file__).parent / "static"

PAGES = {
    "/": "student.html",
    "/diag": "diag.html",
    "/lecturer": "lecturer.html",
    "/lecturer/report": "report.html",
    "/lecturer/homework": "homework.html",
    "/projector": "projector.html",
}

# Matches src="/static/x.js" / href="/static/x.css" (without an existing ?query)
ASSET_REF = re.compile(r'((?:src|href)="/static/[^"?]+\.(?:js|css))"')


def asset_version() -> str:
    """Newest modification time of any static asset; changes whenever a file is edited."""
    try:
        return str(int(max(p.stat().st_mtime for p in STATIC.iterdir() if p.is_file())))
    except ValueError:
        return "0"


def create_app(settings: Settings | None = None, clock: Clock | None = None,
               llm: LLM | None = None, transcriber: Transcriber | None = None,
               media: MediaProcessor | None = None, ocr=None,
               detector: PersonDetector | None = None) -> FastAPI:
    register_local_bin()
    settings = settings or Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(settings=settings, db=Database(settings.db_path), clock=clock or Clock(),
              llm=llm or OpenAICompatibleLLM.from_settings(settings),
              transcriber=transcriber or OpenAICompatibleTranscriber.from_settings(settings),
              media=media or FFmpegMediaProcessor(),
              ocr=ocr,
              detector=detector or YOLOPersonDetector())

    @asynccontextmanager
    async def lifespan(_app):
        yield
        ctx.db.close()

    app = FastAPI(title="Nochach", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.ctx = ctx
    for module in (lessons, checkin, interact, report, homework, export, projector):
        app.include_router(module.router)

    @app.get("/api/health")
    def health():
        return {"ok": True, "now": ctx.now()}

    def page(name: str):
        def handler():
            html = (STATIC / name).read_text(encoding="utf-8")
            # Cache-busting: /static/app.css -> /static/app.css?v=<mtime>, so a browser can never
            # combine a fresh page with stale cached scripts/styles (which made buttons look dead).
            ver = asset_version()
            html = ASSET_REF.sub(lambda m: f'{m.group(1)}?v={ver}"', html)
            return HTMLResponse(html, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
        return handler

    for path, name in PAGES.items():
        app.add_api_route(path, page(name), methods=["GET"], include_in_schema=False)

    @app.get("/sw.js", include_in_schema=False)
    def service_worker():
        return FileResponse(
            STATIC / "sw.js",
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
        )

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Referrer-Policy", "no-referrer")  # keeps the lecturer key out of referrers
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Permissions-Policy", "microphone=(self), camera=()")
        if request.url.path.startswith("/static/"):
            # Always revalidate static assets (cheap thanks to ETag) so edits appear immediately.
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response

    return app
