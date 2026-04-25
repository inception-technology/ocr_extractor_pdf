"""
routes.py — Auth + Main blueprints.
"""
import json
import logging
import os
import uuid
from pathlib import Path

import magic
from flask import (Blueprint, abort, flash, jsonify, redirect,
                   render_template, request, url_for, current_app)
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.utils import secure_filename

from . import limiter
from .auth import User
from .database import get_db
from .modules.extractor import extract_pdf

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
auth_bp = Blueprint("auth", __name__)
main_bp = Blueprint("main", __name__)

ALLOWED_EXTENSIONS = {"pdf"}
ALLOWED_MIME_TYPES  = {"application/pdf"}
MAX_FILENAME_LEN    = 120


def _safe_next(next_url: str | None) -> str:
    """Prevent open-redirect: only allow relative paths."""
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return url_for("main.dashboard")


def allowed_file(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
        and len(filename) <= MAX_FILENAME_LEN
    )


def allowed_mime(filepath: str) -> bool:
    """Verify real MIME type via magic bytes — not just the extension."""
    try:
        mime = magic.from_file(filepath, mime=True)
        return mime in ALLOWED_MIME_TYPES
    except Exception:
        return False


# ─────────────────────────────────────────────
# AUTH ROUTES
# ─────────────────────────────────────────────

@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])   # brute-force protection
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()[:80]
        password = request.form.get("password", "")

        user = User.verify_password(username, password)
        if user:
            login_user(user, remember=False)   # no persistent cookie in prod
            logger.info("Login success: user=%s ip=%s", username, request.remote_addr)
            flash(f"Bienvenue, {user.username} !", "success")
            return redirect(_safe_next(request.args.get("next")))

        # Generic message — don't reveal whether username or password is wrong
        logger.warning("Login failed: user=%s ip=%s", username, request.remote_addr)
        flash("Identifiants incorrects.", "danger")

    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Déconnexion réussie.", "info")
    return redirect(url_for("auth.login"))


# ─────────────────────────────────────────────
# MAIN ROUTES
# ─────────────────────────────────────────────

@main_bp.route("/")
@login_required
def dashboard():
    conn = get_db()
    extractions = conn.execute(
        "SELECT * FROM extractions WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
        (current_user.id,)
    ).fetchall()
    conn.close()
    return render_template("dashboard.html", extractions=extractions)


MAX_UPLOADS_PER_USER = 10


@main_bp.route("/upload", methods=["POST"])
@login_required
@limiter.limit("20 per hour")
def upload():
    # ── Quota check ──────────────────────────────────────────────
    conn = get_db()
    count = conn.execute(
        "SELECT COUNT(*) FROM extractions WHERE user_id = ?",
        (current_user.id,)
    ).fetchone()[0]
    conn.close()
    if count >= MAX_UPLOADS_PER_USER:
        flash(
            f"Quota atteint : vous avez déjà {MAX_UPLOADS_PER_USER} documents. "
            "Supprimez-en un pour en importer un nouveau.",
            "warning"
        )
        return redirect(url_for("main.dashboard"))

    if "pdf_file" not in request.files:
        flash("Aucun fichier sélectionné.", "warning")
        return redirect(url_for("main.dashboard"))

    file = request.files["pdf_file"]
    if not file or not file.filename or not allowed_file(file.filename):
        flash("Fichier invalide. Seuls les PDF sont acceptés.", "danger")
        return redirect(url_for("main.dashboard"))

    filename = secure_filename(file.filename)
    if not filename:
        abort(400)

    # Save to a temp path first so we can check magic bytes
    unique_name = f"{uuid.uuid4().hex}_{filename}"
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    filepath = upload_dir / unique_name

    # Path traversal guard: is_relative_to is exact (unlike startswith which has
    # the /uploads vs /uploads2 edge-case false positive)
    try:
        filepath.relative_to(upload_dir)
    except ValueError:
        logger.error("Path traversal attempt: user=%s filename=%s", current_user.id, filename)
        abort(400)

    file.save(filepath)

    # Magic bytes validation — reject after saving if MIME is wrong
    if not allowed_mime(str(filepath)):
        filepath.unlink(missing_ok=True)
        logger.warning("Rejected non-PDF upload: user=%s filename=%s", current_user.id, filename)
        flash("Le fichier n'est pas un PDF valide.", "danger")
        return redirect(url_for("main.dashboard"))

    # Register extraction in DB (store the UUID filename to allow later deletion)
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO extractions (user_id, filename, stored_filename, status) VALUES (?, ?, ?, 'processing')",
        (current_user.id, filename, unique_name),
    )
    extraction_id = cursor.lastrowid
    conn.commit()
    conn.close()

    # Run extraction (synchronous for POC — would be Celery task in production)
    try:
        result = extract_pdf(filepath)
        result_json = json.dumps(result, ensure_ascii=False, indent=2)
        pages_count = result["document"]["pages"]
        method = result["document"]["type"]
        conn = get_db()
        conn.execute(
            """UPDATE extractions
               SET status='done', pages=?, method=?, result_json=?
               WHERE id=?""",
            (pages_count, method, result_json, extraction_id),
        )
        conn.commit()
        conn.close()
        flash(f"Extraction réussie — {pages_count} page(s) traitée(s).", "success")
    except Exception as exc:
        conn = get_db()
        conn.execute(
            "UPDATE extractions SET status='error' WHERE id=?",
            (extraction_id,),
        )
        conn.commit()
        conn.close()
        flash(f"Erreur lors de l'extraction : {exc}", "danger")

    return redirect(url_for("main.result", extraction_id=extraction_id))


@main_bp.route("/result/<int:extraction_id>")
@login_required
def result(extraction_id: int):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM extractions WHERE id = ? AND user_id = ?",
        (extraction_id, current_user.id),
    ).fetchone()
    conn.close()
    if not row:
        flash("Extraction introuvable.", "danger")
        return redirect(url_for("main.dashboard"))

    result_data = None
    if row["result_json"]:
        result_data = json.loads(row["result_json"])

    return render_template("result.html", extraction=row, result=result_data)


@main_bp.route("/delete/<int:extraction_id>", methods=["POST"])
@login_required
def delete_extraction(extraction_id: int):
    """Delete an extraction record and its associated PDF file."""
    conn = get_db()
    row = conn.execute(
        "SELECT stored_filename FROM extractions WHERE id = ? AND user_id = ?",
        (extraction_id, current_user.id),
    ).fetchone()

    if not row:
        conn.close()
        flash("Extraction introuvable.", "danger")
        return redirect(url_for("main.dashboard"))

    # Delete physical PDF file if it exists
    stored = row["stored_filename"]
    if stored:
        upload_dir = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
        filepath = (upload_dir / stored).resolve()
        try:
            # Safety: confirm file is strictly inside upload dir
            filepath.relative_to(upload_dir)
            filepath.unlink(missing_ok=True)
            logger.info("Deleted PDF file: user=%s file=%s", current_user.id, stored)
        except ValueError:
            logger.error("Blocked suspicious delete path: user=%s file=%s", current_user.id, stored)
        except OSError as e:
            # File already gone or permissions issue — log and continue
            logger.warning("Could not delete file %s: %s", stored, e)

    # Delete DB record
    conn.execute("DELETE FROM extractions WHERE id = ? AND user_id = ?",
                 (extraction_id, current_user.id))
    conn.commit()
    conn.close()

    flash("Document supprimé.", "success")
    return redirect(url_for("main.dashboard"))


@main_bp.route("/api/result/<int:extraction_id>")
@login_required
@limiter.limit("60 per hour")
def api_result(extraction_id: int):
    """Raw JSON endpoint for the extraction result."""
    conn = get_db()
    row = conn.execute(
        "SELECT result_json FROM extractions WHERE id = ? AND user_id = ?",
        (extraction_id, current_user.id),
    ).fetchone()
    conn.close()
    if not row or not row["result_json"]:
        return jsonify({"error": "Not found"}), 404
    response = current_app.response_class(
        row["result_json"], mimetype="application/json"
    )
    # Prevent browser from rendering JSON as HTML
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Disposition"] = f"attachment; filename=result_{extraction_id}.json"
    return response
