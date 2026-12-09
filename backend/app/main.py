"""FastAPI application entry point."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import alerts, dashboard, datasets, health, pipelines, quality
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Data Quality & Observability Platform API",
)

# Allow the dashboard (a different origin) to call this API from the browser.
# Only the origins we list are allowed; no cookies/credentials are involved.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(datasets.router)
app.include_router(quality.router)
app.include_router(pipelines.router)
app.include_router(alerts.router)
app.include_router(dashboard.router)