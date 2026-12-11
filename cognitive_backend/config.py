import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("CIVILIZATION_DATA_DIR", ROOT / "data"))
DATABASE_PATH = Path(os.getenv("CIVILIZATION_DB", DATA_DIR / "civilization.db"))
DATABASE_URL = os.getenv("DATABASE_URL")
TELEMETRY_DIR = Path(os.getenv("CIVILIZATION_TELEMETRY_DIR", ROOT / "telemetry"))
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
DAY_MODEL = os.getenv("OLLAMA_DAY_MODEL", "village-day-3b")
NIGHT_MODEL = os.getenv("OLLAMA_NIGHT_MODEL", "village-night-7b")
OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "12"))
CORS_ORIGINS = tuple(
    origin.strip()
    for origin in os.getenv(
        "CIVILIZATION_CORS_ORIGINS",
        "https://shivbatra999.github.io",
    ).split(",")
    if origin.strip()
)
MAX_CONTEXT_TOKENS = 2048
Q_ALPHA = 0.15
Q_GAMMA = 0.9
