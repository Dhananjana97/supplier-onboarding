"""FastAPI application: UI pages and JSON endpoints."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from onboarding.web.health import check_health

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

app = FastAPI(title="Supplier Onboarding Agent")


@app.get("/health")
async def health() -> JSONResponse:
    h = await check_health()
    body = {"ok": h.ok, "database": h.database, "broker": h.broker, "workers": h.workers}
    return JSONResponse(body, status_code=200 if h.ok else 503)


@app.get("/", response_class=HTMLResponse)
async def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "home.html", {"health": await check_health()})
