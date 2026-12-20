"""Ports / URLs / knobs. Owner: Dev4 (platform). Change only via PR."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
HOST = "127.0.0.1"

PORTS = {
    "gateway": 8000,
    "buyer": 8001,
    "supplier": 8002,
    "logistics": 8003,
    "market": 8004,
    "human_seller": 8005,
    "interloop_mcp": 8101,
    "nishat_mcp": 8102,
}

# Delay between agent steps so the dashboard looks "live". Smoke test sets 0.
STEP_DELAY = float(os.getenv("STEP_DELAY", "0.9"))
MAX_ROUNDS = int(os.getenv("MAX_ROUNDS", "6"))


def url(name: str) -> str:
    return os.getenv(f"{name.upper()}_URL", f"http://{HOST}:{PORTS[name]}")
