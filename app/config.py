import os
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", "/app/data"))
DB_PATH = DATA_DIR / "db.sqlite"
SESSION_KEY_PATH = DATA_DIR / "session.key"
FERNET_KEY_PATH = DATA_DIR / "fernet.key"

MC_BIN = os.getenv("MC_BIN", "mc")
MC_CONFIG_DIR = Path(os.getenv("MC_CONFIG_DIR", "/run/minio-sync/mc"))

APP_NAME = os.getenv("APP_NAME", "MinIO Sync")
APP_PORT = int(os.getenv("APP_PORT", "8080"))

# Roles, ordered from least to most privileged.
ROLE_RANK = {"viewer": 1, "operator": 2, "admin": 3}
ROLES = tuple(ROLE_RANK.keys())

# Polling / retention defaults; can be changed from Settings (stored in DB).
DEFAULT_SETTINGS = {
    "poll_interval_sec": "20",
    "bucket_refresh_sec": "60",
    "retention_days": "30",
    "free_space_warn_pct": "20",
    "pending_warn_minutes": "15",
    "auth_mode": "basic",
}

SETTING_TYPES = {
    "poll_interval_sec": int,
    "bucket_refresh_sec": int,
    "retention_days": int,
    "free_space_warn_pct": int,
    "pending_warn_minutes": int,
    "auth_mode": str,
}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MC_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
