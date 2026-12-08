"""Application configuration.

Every secret and deployment-specific value is read from the environment
(see ``.env.example``). Nothing sensitive is hard-coded here.
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"

load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    # --- Core -------------------------------------------------------------
    SECRET_KEY = os.getenv("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{(INSTANCE_DIR / 'fraudshield.db').as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"timeout": 15}}

    # --- Sessions / cookies -------------------------------------------------
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=_int("SESSION_HOURS", 8))
    WTF_CSRF_TIME_LIMIT = None

    # --- Uploads ------------------------------------------------------------
    MAX_CONTENT_LENGTH = _int("MAX_UPLOAD_MB", 25) * 1024 * 1024
    DATASET_DIR = INSTANCE_DIR / "datasets"
    MODEL_DIR = INSTANCE_DIR / "models"
    REPORT_DIR = INSTANCE_DIR / "reports"
    ALLOWED_DATASET_EXTENSIONS = {"csv"}

    # --- Real-time streaming (Apache Kafka is the only backend) --------------
    # The app refuses to start when the broker is unreachable: there is no
    # in-process fallback queue.
    KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "fraudshield-detector")
    TOPIC_TRANSACTIONS = os.getenv("TOPIC_TRANSACTIONS", "bank.transactions")
    TOPIC_DECISIONS = os.getenv("TOPIC_DECISIONS", "bank.decisions")
    RUN_STREAM_WORKER = _bool("RUN_STREAM_WORKER", True)
    # Tests only: start the consumer without the expiry-sweeper thread. The
    # test suite injects a synchronous broker through ``create_app(broker=...)``.
    STREAM_SYNC = False

    # --- OTP verification -------------------------------------------------------
    OTP_LENGTH = 6
    OTP_TTL_SECONDS = _int("OTP_TTL_SECONDS", 120)
    OTP_MAX_ATTEMPTS = _int("OTP_MAX_ATTEMPTS", 3)
    # inapp -> OTP arrives in the in-app secure inbox (simulated SMS)
    # email -> OTP is e-mailed through SMTP and hidden from the in-app inbox
    OTP_DELIVERY = os.getenv("OTP_DELIVERY", "inapp").lower()

    # --- Transaction PIN (Paytm / UPI-style) ------------------------------------
    PIN_LENGTH = 4
    PIN_MAX_FAILURES = _int("PIN_MAX_FAILURES", 5)
    PIN_LOCK_MINUTES = _int("PIN_LOCK_MINUTES", 5)

    # --- Outbound e-mail (optional) -----------------------------------------------
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = _int("SMTP_PORT", 587)
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "")

    # --- Machine learning -----------------------------------------------------------
    SYNTHETIC_ROWS = _int("SYNTHETIC_ROWS", 60000)
    SYNTHETIC_FRAUD_RATE = _float("SYNTHETIC_FRAUD_RATE", 0.05)
    RANDOM_SEED = _int("RANDOM_SEED", 123)
    MIN_PRECISION = _float("MIN_PRECISION", 0.20)

    # --- Accounts ----------------------------------------------------------------------
    OPENING_BALANCE = _float("OPENING_BALANCE", 50000.0)
    MAX_TRANSACTION_AMOUNT = _float("MAX_TRANSACTION_AMOUNT", 1000000.0)
    LOGIN_MAX_FAILURES = _int("LOGIN_MAX_FAILURES", 5)
    LOGIN_LOCK_MINUTES = _int("LOGIN_LOCK_MINUTES", 10)
    CURRENCY_SYMBOL = os.getenv("CURRENCY_SYMBOL", "₹")

    PAGE_SIZE = 12


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-only-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    STREAM_SYNC = True
    RUN_STREAM_WORKER = False
    SYNTHETIC_ROWS = 6000
    OTP_DELIVERY = "inapp"
