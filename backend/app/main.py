from __future__ import annotations

import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api.routes import router
import logging

from .config import CORS_ORIGINS, FIGURES_DIR
from .db import init_db
from .rag.retriever import get_retriever

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs full request URLs at INFO; keep it quiet so nothing sensitive is ever echoed.
logging.getLogger("httpx").setLevel(logging.WARNING)

app = FastAPI(
    title="The Living Book — Scanning Transmission Electron Microscopy",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    # Previously allow_origins=["*"] with allow_credentials=True. The app has no auth, so any
    # website open in the user's browser could read/delete their notes. Restrict to the UI origins.
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    # Pre-warm embedding and reranker models in the background so cold-start
    # /api/ai/ask calls do not stall waiting for PyTorch model initialization.
    threading.Thread(target=get_retriever, daemon=True).start()


FIGURES_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/figures", StaticFiles(directory=str(FIGURES_DIR)), name="figures")
app.include_router(router)
