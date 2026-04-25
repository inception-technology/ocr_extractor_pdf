"""
PDF Extraction POC
Flask application factory.
"""
import logging
import os
import secrets
from datetime import timedelta
from flask import Flask, request
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

from .database import init_db
from .auth import User

load_dotenv()


def _configure_logging() -> None:
    """Initialize application logging once with an env-driven level."""
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["200 per day", "60 per hour"],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
)


def _check_secret_key(key: str) -> str:
    """Refuse weak fallback keys in production."""
    weak = {"dev-secret-change-me", "change-me-in-prod", "change-me-in-production", ""}
    if os.getenv("FLASK_ENV", "production") != "development" and key in weak:
        raise RuntimeError(
            "SECRET_KEY is not set or uses a weak default. "
            "Set a strong random value: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    return key


def create_app() -> Flask:
    _configure_logging()
    app = Flask(__name__)

    # ── Security config ──────────────────────────────────────────
    secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")
    app.secret_key = _check_secret_key(secret_key)

    app.config["UPLOAD_FOLDER"] = os.getenv("UPLOAD_FOLDER", "./uploads")
    app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_CONTENT_LENGTH", 16 * 1024 * 1024))

    # Session hardening
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    # SECURE cookie only if explicitly enabled (requires HTTPS).
    # Set COOKIE_SECURE=true in .env once TLS is configured.
    app.config["SESSION_COOKIE_SECURE"] = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)
    app.config["WTF_CSRF_TIME_LIMIT"] = 3600  # CSRF token valid 1h

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # ── Extensions ───────────────────────────────────────────────
    csrf.init_app(app)
    limiter.init_app(app)
    init_db()

    # ── Flask-Login ──────────────────────────────────────────────
    login_manager = LoginManager()
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Connectez-vous pour accéder à cette page."
    login_manager.login_message_category = "warning"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.get_by_id(int(user_id))

    # ── Security headers (applied on every response) ─────────────
    @app.after_request
    def set_security_headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        # CSP: allow Bootstrap + Bootstrap-Icons from cdnjs only
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://cdnjs.cloudflare.com; "
            "style-src 'self' https://cdnjs.cloudflare.com 'unsafe-inline'; "
            "font-src https://cdnjs.cloudflare.com; "
            "img-src 'self' data:; "
            "object-src 'none'; "
            "base-uri 'self';"
        )
        if os.getenv("COOKIE_SECURE", "false").lower() == "true":
            # Only send HSTS when TLS is actually in place
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    # ── Blueprints ───────────────────────────────────────────────
    from .routes import auth_bp, main_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    return app
