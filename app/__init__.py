"""FraudShield application factory."""
import logging
import secrets
import threading
from functools import partial
from pathlib import Path

from flask import Flask, g, request
from flask_login import current_user
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from config import Config

from .extensions import csrf, db, login_manager
from .utils import formatting

DEVICE_COOKIE = "fs_device"


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record):
    """Enforce foreign keys and let the web and stream threads share SQLite safely."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()


def create_app(config_object=Config, *, start_streaming: bool = True, broker=None) -> Flask:
    """Build the Flask app.

    ``start_streaming=False`` is used by the management CLI (setup/train), which
    never publishes messages and must work before Kafka is started. ``broker``
    lets the test suite inject a synchronous broker; production always uses
    :func:`app.services.streaming.create_broker` (Kafka).
    """
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_object)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is not set. Run `python manage.py setup` (creates .env) "
            "or copy .env.example to .env and fill it in."
        )
    Path(app.root_path).parent.joinpath("instance").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("kafka").setLevel(logging.ERROR)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to continue."
    login_manager.login_message_category = "info"

    from . import models  # noqa: F401  (register tables)
    from .routes import register_blueprints
    from .utils.errors import register_error_handlers

    register_blueprints(app)
    register_error_handlers(app)
    _register_template_helpers(app)
    _register_request_hooks(app)

    with app.app_context():
        db.create_all()
        _ensure_user_pin_columns()

    if start_streaming:
        _start_streaming(app, broker)
    else:
        app.extensions["broker"] = None
        app.extensions["stream_stop"] = threading.Event()
    return app


@login_manager.user_loader
def load_user(user_id: str):
    from .models import User

    return db.session.get(User, int(user_id)) if user_id.isdigit() else None


def _ensure_user_pin_columns() -> None:
    """Add Transaction PIN columns to an existing SQLite users table if absent."""
    if db.engine.dialect.name != "sqlite":
        return
    cols = {row[1] for row in db.session.execute(text("PRAGMA table_info(users)"))}
    migrations = {
        "transaction_pin_hash": "ALTER TABLE users ADD COLUMN transaction_pin_hash VARCHAR(255)",
        "failed_pin_attempts": "ALTER TABLE users ADD COLUMN failed_pin_attempts INTEGER NOT NULL DEFAULT 0",
        "pin_locked_until": "ALTER TABLE users ADD COLUMN pin_locked_until DATETIME",
    }
    changed = False
    for name, ddl in migrations.items():
        if name not in cols:
            db.session.execute(text(ddl))
            changed = True
    if changed:
        db.session.commit()


def _start_streaming(app: Flask, broker=None) -> None:
    """Connect the broker and, in the web process, run the fraud-detection consumer."""
    from .services import pipeline
    from .services.streaming import create_broker

    broker = broker or create_broker(app.config)
    app.extensions["broker"] = broker
    app.extensions["stream_stop"] = threading.Event()

    if app.config["RUN_STREAM_WORKER"]:
        broker.start_consumer(app.config["TOPIC_TRANSACTIONS"], partial(pipeline.handle_message, app))
        pipeline.start_expiry_sweeper(app)
    elif app.config.get("STREAM_SYNC"):
        # Test configuration: the injected broker delivers inline; no sweeper thread.
        broker.start_consumer(app.config["TOPIC_TRANSACTIONS"], partial(pipeline.handle_message, app))


def _register_template_helpers(app: Flask) -> None:
    app.jinja_env.filters.update(
        money=formatting.money, percent=formatting.percent, titleize=formatting.titleize,
    )

    @app.context_processor
    def inject_globals():
        from .models import Notification

        unread = 0
        if current_user.is_authenticated and not current_user.is_admin:
            unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        return {
            "currency": app.config["CURRENCY_SYMBOL"],
            "unread_notifications": unread,
            "stream_backend": app.extensions["broker"].name if app.extensions.get("broker") else "kafka",
            "otp_ttl_seconds": app.config["OTP_TTL_SECONDS"],
        }


def _register_request_hooks(app: Flask) -> None:
    @app.before_request
    def identify_device():
        g.device_token = request.cookies.get(DEVICE_COOKIE)
        g.new_device_token = None
        if not g.device_token:
            g.device_token = g.new_device_token = secrets.token_urlsafe(32)

    @app.after_request
    def finalize(response):
        if g.get("new_device_token"):
            response.set_cookie(
                DEVICE_COOKIE, g.new_device_token, max_age=365 * 24 * 3600, httponly=True,
                samesite="Lax", secure=app.config["SESSION_COOKIE_SECURE"],
            )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'",
        )
        if request.path.startswith("/api/") or current_user.is_authenticated:
            response.headers.setdefault("Cache-Control", "no-store")
        return response
