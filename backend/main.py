import logging

from fastapi import FastAPI

from fastapi.middleware.cors import CORSMiddleware
from app.api.chat import router as chat_router
from app.api.scan import router as scan_router
from app.api.extract import router as extract_router
from app.api.embed import router as embed_router
from app.core.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)

app = FastAPI(
    title=settings.app_name,
    description="AI-powered knowledge operating system for your filesystem.",
    version="0.1.0",
)

# Configure CORS Middleware to allow cross-origin requests from pywebview client
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os

app.include_router(chat_router)
app.include_router(scan_router)
app.include_router(extract_router)
app.include_router(embed_router)

# Mount React static frontend if it has been built
frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend", "dist"))
if os.path.exists(frontend_dist):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dist, "assets")), name="assets")

    @app.get("/")
    def read_root():
        return FileResponse(os.path.join(frontend_dist, "index.html"))