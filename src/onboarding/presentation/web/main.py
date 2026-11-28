"""FastAPI application: mounts the static files and registers the routers.

Run: uvicorn onboarding.presentation.web.main:app
"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from onboarding.presentation.web.dependencies import WEB_DIR
from onboarding.presentation.web.routes import actions, health, pages, streams

app = FastAPI(title="Supplier Onboarding Agent")
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

for module in (health, pages, actions, streams):
    app.include_router(module.router)
