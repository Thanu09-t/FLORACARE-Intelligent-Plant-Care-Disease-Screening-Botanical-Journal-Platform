"""Vercel ASGI serverless entrypoint for the FLORACARE FastAPI application."""

import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"

for path_str in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

try:
    from app.main import app  # noqa: E402, F401
except Exception:
    traceback.print_exc()
    raise
