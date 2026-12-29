"""Environment-based configuration for the Sarvya backend.

All secrets and deployment settings come from environment variables (loaded
from `backend/.env` when present). No secret is hardcoded here.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.pool import StaticPool

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_list(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _supabase_key(primary_name: str, legacy_name: str) -> str:
    """Read a Supabase API key from the new env name, falling back to the legacy name.

    Accepts a plain string (`sb_publishable_...`, `sb_secret_...`, legacy `eyJ...`)
    or a JSON object such as `{"default": "sb_secret_..."}` used by some Supabase
    environments.
    """
    for name in (primary_name, legacy_name):
        raw = (os.getenv(name) or "").strip()
        if not raw:
            continue
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                value = parsed.get("default") or next(iter(parsed.values()), "")
                if isinstance(value, str) and value.strip():
                    return value.strip()
                continue
        return raw
    return ""


class BaseConfig:
    """Settings shared by every environment."""

    ENVIRONMENT = "development"  # development | testing | production
    APP_NAME = "Sarvya Road Infrastructure Intelligence API"
    API_PREFIX = "/api/v1"

    # Flask / security
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
    # Optional shared secret for the lightweight Render keep-alive endpoint.
    # When set, callers must send it in the X-Wakeup-Token header.
    WAKEUP_TOKEN = os.getenv("WAKEUP_TOKEN", "").strip()
    JSON_SORT_KEYS = False
    PROPAGATE_EXCEPTIONS = False

    # Database -----------------------------------------------------------------
    # Supabase PostgreSQL connection string. Falls back to a local SQLite file
    # so the app runs without external services during development.
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'instance' / 'pavexa_dev.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # The SQLite fallback waits longer for locks because the API, relay and local worker share it.
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"pool_pre_ping": True, "connect_args": {"timeout": 30}}
        if SQLALCHEMY_DATABASE_URI.startswith("sqlite")
        else {"pool_pre_ping": True}
    )
    SQLALCHEMY_SESSION_OPTIONS = {"expire_on_commit": False}

    # Supabase -----------------------------------------------------------------
    SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    # New Supabase API keys (settings -> API Keys -> Publishable and secret API keys).
    # Publishable key replaces the legacy anon key; secret key replaces service_role.
    SUPABASE_PUBLISHABLE_KEY = _supabase_key("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY")
    SUPABASE_SECRET_KEY = _supabase_key("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY")
    # Legacy aliases kept so older configs and code paths still resolve the same value.
    SUPABASE_ANON_KEY = SUPABASE_PUBLISHABLE_KEY
    SUPABASE_SERVICE_ROLE_KEY = SUPABASE_SECRET_KEY
    SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")
    SUPABASE_JWT_AUDIENCE = os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated")
    SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "report-images")
    SUPABASE_STORAGE_SIGNED_URL_TTL = _env_int("SUPABASE_STORAGE_SIGNED_URL_TTL", 3600)
    LOCAL_SIGNED_URL_TTL = _env_int("LOCAL_SIGNED_URL_TTL", 3600)
    SUPABASE_CREDENTIALS_CHECKED = True

    # Phase 3: Privacy redaction (faces, number plates, EXIF stripping) -------------
    PRIVACY_REDACTION_ENABLED = _env_bool("PRIVACY_REDACTION_ENABLED", True)
    PRIVACY_REDACTION_JPEG_QUALITY = _env_int("PRIVACY_REDACTION_JPEG_QUALITY", 86)
    PRIVACY_FACE_MODEL_PATH = os.getenv("PRIVACY_FACE_MODEL_PATH", "").strip()
    PRIVACY_FACE_CASCADE_PATH = os.getenv("PRIVACY_FACE_CASCADE_PATH", "").strip()
    PRIVACY_PLATE_CASCADE_PATH = os.getenv("PRIVACY_PLATE_CASCADE_PATH", "").strip()

    # Authentication -------------------------------------------------------------
    AUTH_PROVIDER = os.getenv("AUTH_PROVIDER", "auto").strip().lower()
    JWT_ACCESS_TOKEN_TTL_MINUTES = _env_int("JWT_ACCESS_TOKEN_TTL_MINUTES", 60)
    JWT_REFRESH_TOKEN_TTL_DAYS = _env_int("JWT_REFRESH_TOKEN_TTL_DAYS", 7)
    JWT_ISSUER = "pavexa-local"

    # Uploads --------------------------------------------------------------------
    UPLOAD_FOLDER = str(BASE_DIR / os.getenv("UPLOAD_FOLDER", "uploads"))
    MAX_CONTENT_LENGTH = _env_int("MAX_CONTENT_LENGTH_MB", 10) * 1024 * 1024
    ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}
    ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

    # HTTP -----------------------------------------------------------------------
    CORS_ORIGINS = _env_list("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    DEFAULT_PAGE_SIZE = 20
    MAX_PAGE_SIZE = 100

    # Rate limiting --------------------------------------------------------------
    # auto = Redis when RATE_LIMIT_REDIS_URL or REDIS_URL is set, else in-memory.
    # redis = shared across API workers; memory = single process (development/tests only).
    RATE_LIMIT_BACKEND = os.getenv("RATE_LIMIT_BACKEND", "auto").strip().lower()
    RATE_LIMIT_REDIS_URL = os.getenv("RATE_LIMIT_REDIS_URL", "").strip()
    RATE_LIMIT_KEY_PREFIX = os.getenv("RATE_LIMIT_KEY_PREFIX", "pavexa:rate-limit").strip() or "pavexa:rate-limit"

    # Logging --------------------------------------------------------------------
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
    LOG_FORMAT = os.getenv("LOG_FORMAT", "json").lower()

    # Bootstrap admin (optional, used by `flask create-admin`)
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
    ADMIN_FULL_NAME = os.getenv("ADMIN_FULL_NAME", "Platform Administrator")

    # Phase 2: inference service ---------------------------------------------------
    INFERENCE_ENABLED = _env_bool("INFERENCE_ENABLED", True)
    # auto = CUDA when available, else CPU. Never assumes a GPU.
    INFERENCE_DEVICE = os.getenv("INFERENCE_DEVICE", "auto").strip().lower()
    # Existing weights, kept under their original file names (never renamed or modified).
    INFERENCE_MAIN_WEIGHTS = os.getenv("INFERENCE_MAIN_WEIGHTS", str(BASE_DIR / "models" / "yolo26s(1024).pt"))
    INFERENCE_SECONDARY_WEIGHTS = os.getenv("INFERENCE_SECONDARY_WEIGHTS", str(BASE_DIR / "models" / "yolo26s(640).pt"))
    INFERENCE_MAIN_IMGSZ = _env_int("INFERENCE_MAIN_IMGSZ", 1088)          # main model inference size
    INFERENCE_SECONDARY_IMGSZ = _env_int("INFERENCE_SECONDARY_IMGSZ", 640)  # second model inference size
    INFERENCE_MAIN_TTA = _env_bool("INFERENCE_MAIN_TTA", True)              # TTA on the main model only
    INFERENCE_NMS_IOU = float(os.getenv("INFERENCE_NMS_IOU", "0.45"))
    INFERENCE_RAW_CONF = float(os.getenv("INFERENCE_RAW_CONF", "0.001"))   # candidate floor fed to WBF
    INFERENCE_CONFIDENCE_THRESHOLD = float(os.getenv("INFERENCE_CONFIDENCE_THRESHOLD", "0.25"))
    INFERENCE_LOW_CONFIDENCE_FLOOR = float(os.getenv("INFERENCE_LOW_CONFIDENCE_FLOOR", "0.10"))
    INFERENCE_WBF_IOU = float(os.getenv("INFERENCE_WBF_IOU", "0.55"))
    INFERENCE_WBF_WEIGHTS = [float(value) for value in _env_list("INFERENCE_WBF_WEIGHTS", "1.0,1.0")]
    INFERENCE_MAX_DETECTIONS = _env_int("INFERENCE_MAX_DETECTIONS", 100)
    INFERENCE_CLASS_CODES = _env_list("INFERENCE_CLASS_CODES", "D00,D10,D20,D40")
    INFERENCE_WARMUP_ENABLED = _env_bool("INFERENCE_WARMUP_ENABLED", True)
    # Working copy cap for inference only; the stored original is never changed.
    INFERENCE_MAX_WORKING_DIMENSION = _env_int("INFERENCE_MAX_WORKING_DIMENSION", 2048)
    INFERENCE_PREVIEW_ENABLED = _env_bool("INFERENCE_PREVIEW_ENABLED", True)
    INFERENCE_PREVIEW_JPEG_QUALITY = _env_int("INFERENCE_PREVIEW_JPEG_QUALITY", 85)

    # Image quality gates (poor quality sends a report to manual review)
    QUALITY_MIN_SHORT_SIDE = _env_int("QUALITY_MIN_SHORT_SIDE", 320)
    QUALITY_BLUR_LAPLACIAN_MIN = float(os.getenv("QUALITY_BLUR_LAPLACIAN_MIN", "60"))
    QUALITY_MIN_BRIGHTNESS = float(os.getenv("QUALITY_MIN_BRIGHTNESS", "40"))
    QUALITY_MAX_BRIGHTNESS = float(os.getenv("QUALITY_MAX_BRIGHTNESS", "225"))
    QUALITY_MIN_CONTRAST = float(os.getenv("QUALITY_MIN_CONTRAST", "15"))

    # Phase 2: queue and worker ------------------------------------------------------
    REDIS_URL = os.getenv("REDIS_URL", "").strip()
    # auto = rq when REDIS_URL is set, else local (in-process dev runner); rq | local | memory
    QUEUE_BACKEND = os.getenv("QUEUE_BACKEND", "auto").strip().lower()
    RQ_QUEUE_NAME = os.getenv("RQ_QUEUE_NAME", "pavexa-inference")
    INFERENCE_JOB_TIMEOUT_SECONDS = _env_int("INFERENCE_JOB_TIMEOUT_SECONDS", 300)
    INFERENCE_MAX_ATTEMPTS = _env_int("INFERENCE_MAX_ATTEMPTS", 3)
    INFERENCE_RETRY_INTERVALS = [int(value) for value in _env_list("INFERENCE_RETRY_INTERVALS", "10,30,60")]
    INFERENCE_STALE_JOB_SECONDS = _env_int("INFERENCE_STALE_JOB_SECONDS", 900)
    OUTBOX_SWEEP_INTERVAL_SECONDS = _env_int("OUTBOX_SWEEP_INTERVAL_SECONDS", 15)
    WORKER_HEARTBEAT_SECONDS = _env_int("WORKER_HEARTBEAT_SECONDS", 15)
    WORKER_STALE_AFTER_SECONDS = _env_int("WORKER_STALE_AFTER_SECONDS", 60)
    OUTBOX_RELAY_ENABLED = _env_bool("OUTBOX_RELAY_ENABLED", True)
    WORKER_MODE = os.getenv("WORKER_MODE", "auto").strip().lower()  # auto | simple | fork


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class TestingConfig(BaseConfig):
    ENVIRONMENT = "testing"
    TESTING = True
    DEBUG = False
    PROPAGATE_EXCEPTIONS = False
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    AUTH_PROVIDER = "local"
    SUPABASE_URL = ""
    SUPABASE_SECRET_KEY = ""
    SUPABASE_PUBLISHABLE_KEY = ""
    SUPABASE_SERVICE_ROLE_KEY = ""
    SUPABASE_ANON_KEY = ""
    SECRET_KEY = "testing-secret-key-not-for-production"
    LOG_LEVEL = "WARNING"
    UPLOAD_FOLDER = str(BASE_DIR / "tests" / "_uploads")
    CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
    RATELIMIT_ENABLED = False
    JWT_ACCESS_TOKEN_TTL_MINUTES = 30
    # Tests drive the job functions directly: no background threads or Redis.
    QUEUE_BACKEND = "memory"
    RATE_LIMIT_BACKEND = "memory"
    OUTBOX_RELAY_ENABLED = False
    INFERENCE_WARMUP_ENABLED = False


class ProductionConfig(BaseConfig):
    ENVIRONMENT = "production"
    DEBUG = False
    AUTH_PROVIDER = os.getenv("AUTH_PROVIDER", "supabase").strip().lower()
    # Production requires a real Redis server and the dedicated RQ worker.
    # `backend/.env` is also loaded for local tooling and may contain the
    # development-friendly value `auto`. Normalize that value here so a
    # production Render process cannot fail before binding its HTTP port merely
    # because the deployment environment omitted QUEUE_BACKEND.
    _configured_queue_backend = os.getenv("QUEUE_BACKEND", "rq").strip().lower()
    QUEUE_BACKEND = "rq" if _configured_queue_backend == "auto" else _configured_queue_backend
    OUTBOX_RELAY_ENABLED = _env_bool("OUTBOX_RELAY_ENABLED", True)


CONFIG_BY_NAME = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(name: str | None = None):
    """Return the configuration class for `name` (or APP_ENV)."""
    key = (name or os.getenv("APP_ENV", "development")).strip().lower()
    if key not in CONFIG_BY_NAME:
        raise ValueError(f"Unknown APP_ENV '{key}'. Use one of: {', '.join(CONFIG_BY_NAME)}")
    return CONFIG_BY_NAME[key]
