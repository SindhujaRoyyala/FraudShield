"""Public pages."""
from flask import Blueprint, Response, current_app, jsonify, redirect, render_template, url_for
from flask_login import current_user

from ..services import fraud_model, research

bp = Blueprint("main", __name__)


def home_for(user) -> str:
    return url_for("admin.overview") if user.is_admin else url_for("customer.dashboard")


@bp.get("/")
def landing():
    run = fraud_model.active_run()
    return render_template("pages/public/landing.html", run=run, research=research)


@bp.get("/research")
def research_page():
    return render_template("pages/public/research.html", research=research, run=fraud_model.active_run())


@bp.get("/home")
def home():
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    return redirect(home_for(current_user))


@bp.get("/health")
def health():
    run = fraud_model.active_run()
    broker = current_app.extensions.get("broker")
    return jsonify(
        status="ok",
        stream_backend=broker.name if broker else "not_started",
        model=run.version if run else None,
    )


@bp.get("/sw.js")
def unregister_sw():
    """Evict any stale Service Worker left on this localhost port by another app."""
    js = (
        "self.addEventListener('install', () => self.skipWaiting());\n"
        "self.addEventListener('activate', (e) => {\n"
        "  e.waitUntil((async () => {\n"
        "    const keys = await caches.keys();\n"
        "    await Promise.all(keys.map((k) => caches.delete(k)));\n"
        "    await self.registration.unregister();\n"
        "    const clients = await self.clients.matchAll({ type: 'window' });\n"
        "    clients.forEach((c) => c.navigate(c.url));\n"
        "  })());\n"
        "});\n"
    )
    return Response(js, mimetype="application/javascript", headers={"Cache-Control": "no-store"})
