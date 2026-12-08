"""JSON API for the fraud-operations console (admin only)."""
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import AuditLog, Dataset, ModelRun, Report, Transaction, User
from ..services import (accounts, bootstrap, dataset as dataset_service, fraud_model, pipeline,
                        report_service, simulator, stats, training)
from ..services.notification_service import audit
from ..utils import validators as v
from ..utils.decorators import api_admin_required
from ..utils.errors import ApiError
from ..utils.timeutil import utcnow

bp = Blueprint("api_admin", __name__, url_prefix="/api/admin")


def _payload() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Send a JSON object.", 400)
    return data


def _fail_if(errors: dict) -> None:
    if errors:
        raise ApiError("Please correct the highlighted fields.", 422, errors)


# --------------------------------------------------------------------- dashboard
@bp.get("/overview")
@api_admin_required
def overview():
    range_key = request.args.get("range", "24h")
    if range_key not in stats.RANGES:
        raise ApiError("Unknown range.", 422)
    # Browser offset (minutes east of UTC) so chart buckets follow the viewer's clock.
    offset = max(min(request.args.get("tz", 0, type=int), 840), -720)
    pipeline.expire_overdue()
    return jsonify(stats.overview(range_key, tz_offset_minutes=offset))


@bp.get("/live")
@api_admin_required
def live():
    """Transactions and activity newer than the ids the client already has."""
    after = request.args.get("after", 0, type=int)
    after_log = request.args.get("after_log", 0, type=int)
    query = Transaction.query.filter(Transaction.source != "seed")
    if after:
        fresh = query.filter(Transaction.id > after).order_by(Transaction.id.desc()).limit(40).all()
    else:
        fresh = query.order_by(Transaction.id.desc()).limit(12).all()
    # Rows the client is still showing as unsettled may have changed since.
    watch = [int(i) for i in request.args.get("watch", "").split(",") if i.isdigit()][:40]
    updated = Transaction.query.filter(Transaction.id.in_(watch)).all() if watch else []
    logs = (AuditLog.query.filter(AuditLog.id > after_log).order_by(AuditLog.id.desc()).limit(8).all()
            if after_log else [])
    return jsonify(
        transactions=[t.to_dict(include_owner=True) for t in fresh],
        updated=[t.to_dict(include_owner=True) for t in updated],
        activity=[log.to_dict() for log in logs],
        simulator=simulator.status(),
    )


# ----------------------------------------------------------------------- stream
@bp.get("/stream")
@api_admin_required
def stream_health():
    health = current_app.extensions["broker"].health()
    health["worker_running"] = current_app.config["RUN_STREAM_WORKER"]
    health["queued"] = Transaction.query.filter_by(status=Transaction.STATUS_QUEUED).count()
    health["simulator"] = simulator.status()
    return jsonify(health)


@bp.post("/simulator")
@api_admin_required
def start_simulator():
    data = _payload()
    values, errors = v.collect(
        total=v.clean_int(data.get("total"), "Transactions", 1, 500),
        fraud_percent=v.clean_float(data.get("fraud_percent"), "Fraud share", 0, 100),
        rate=v.clean_float(data.get("rate"), "Rate", 0.2, 10),
    )
    _fail_if(errors)
    if fraud_model.active_run() is None:
        raise ApiError("Train a model before starting the simulator.", 409)
    started = simulator.start(
        current_app._get_current_object(), values["total"], values["fraud_percent"] / 100,
        values["rate"], bool(data.get("respond", True)),
    )
    if not started:
        raise ApiError("A simulation is already running.", 409)
    audit("simulator_started",
          f"Simulator publishing {values['total']} transactions ({values['fraud_percent']:.0f}% fraud scenarios).",
          actor=current_user)
    db.session.commit()
    return jsonify(simulator=simulator.status()), 202


@bp.delete("/simulator")
@api_admin_required
def stop_simulator():
    simulator.stop()
    return jsonify(simulator=simulator.status())


# ------------------------------------------------------------------------ models
@bp.get("/models/<int:run_id>")
@api_admin_required
def model_detail(run_id):
    run = db.session.get(ModelRun, run_id)
    if run is None:
        raise ApiError("Model run not found.", 404)
    return jsonify(run=run.to_dict(full=True))


@bp.post("/models/train")
@api_admin_required
def train_synthetic():
    data = _payload()
    values, errors = v.collect(
        rows=v.clean_int(data.get("rows"), "Rows", dataset_service.MIN_ROWS, 200000),
        fraud_percent=v.clean_float(data.get("fraud_percent"), "Fraud rate", 0.5, 50),
    )
    _fail_if(errors)
    run = bootstrap.train_synthetic_model(values["rows"], values["fraud_percent"] / 100, current_user)
    return jsonify(run=run.to_dict(), message=f"Model {run.version} trained and activated."), 201


@bp.post("/datasets")
@api_admin_required
def upload_dataset():
    """Upload a labelled CSV, validate it, store it and train a model on it."""
    file = request.files.get("file")
    if file is None or not file.filename:
        raise ApiError("Choose a CSV file to upload.", 422, {"file": "Choose a CSV file."})
    filename = secure_filename(file.filename)
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in current_app.config["ALLOWED_DATASET_EXTENSIONS"]:
        raise ApiError("Only .csv files are accepted.", 422, {"file": "Only .csv files are accepted."})

    bootstrap.ensure_directories()
    stored_name = f"upload-{utcnow():%Y%m%d%H%M%S}-{secrets.token_hex(4)}.csv"
    path = Path(current_app.config["DATASET_DIR"]) / stored_name
    file.save(path)
    try:
        if path.stat().st_size == 0:
            raise dataset_service.DatasetError("The file is empty.")
        data = dataset_service.load_csv(path)
    except dataset_service.DatasetError as exc:
        path.unlink(missing_ok=True)
        raise ApiError(str(exc), 422, {"file": str(exc)}) from exc

    data.to_csv(path, index=False)  # keep only the cleaned rows
    record = Dataset(
        name=filename[:160], kind="uploaded", stored_path=stored_name, rows=len(data),
        fraud_rows=int(data[dataset_service.LABEL_COLUMN].sum()), size_bytes=path.stat().st_size,
        uploaded_by_id=current_user.id,
    )
    db.session.add(record)
    db.session.flush()
    run = training.train_model(data, record, trained_by=current_user,
                               activate=bool(request.form.get("activate", "1") == "1"))
    audit("dataset_uploaded",
          f"Dataset {record.name} ({record.rows:,} rows) uploaded; model {run.version} trained.",
          "success", current_user)
    db.session.commit()
    return jsonify(run=run.to_dict(), dataset=record.to_dict(),
                   message=f"{record.rows:,} rows accepted. Model {run.version} trained."), 201


@bp.post("/models/<int:run_id>/activate")
@api_admin_required
def activate_model(run_id):
    run = db.session.get(ModelRun, run_id)
    if run is None:
        raise ApiError("Model run not found.", 404)
    if not (Path(current_app.config["MODEL_DIR"]) / run.artifact_path).is_file():
        raise ApiError("This model's artifact file is missing; retrain instead.", 409)
    training.activate_run(run)
    audit("model_activated", f"Model {run.version} activated for live scoring.", actor=current_user)
    db.session.commit()
    return jsonify(run=run.to_dict(), message=f"Model {run.version} is now live.")


@bp.delete("/models/<int:run_id>")
@api_admin_required
def delete_model(run_id):
    run = db.session.get(ModelRun, run_id)
    if run is None:
        raise ApiError("Model run not found.", 404)
    if run.is_active:
        raise ApiError("The active model cannot be deleted. Activate another one first.", 409)
    (Path(current_app.config["MODEL_DIR"]) / run.artifact_path).unlink(missing_ok=True)
    audit("model_deleted", f"Model {run.version} deleted.", actor=current_user)
    db.session.delete(run)
    db.session.commit()
    return "", 204


# ------------------------------------------------------------------------- users
@bp.post("/users")
@api_admin_required
def create_user():
    data = _payload()
    values, errors = v.collect(
        full_name=v.clean_name(data.get("full_name"), "Full name"),
        email=v.clean_email(data.get("email")),
        role=v.clean_choice(data.get("role"), (User.ROLE_ADMIN, User.ROLE_CUSTOMER), "role"),
        password=v.check_password(data.get("password")),
    )
    if values["role"] == User.ROLE_CUSTOMER:
        values["home_city"], city_error = v.clean_choice(data.get("home_city"), accounts.CITIES, "city")
        if city_error:
            errors["home_city"] = city_error
    if not errors.get("email") and User.query.filter_by(email=values["email"]).first():
        errors["email"] = "An account with this email already exists."
    _fail_if(errors)

    if values["role"] == User.ROLE_ADMIN:
        user = User(full_name=values["full_name"], email=values["email"], role=User.ROLE_ADMIN)
        user.set_password(values["password"])
        db.session.add(user)
    else:
        user = accounts.create_customer(values["full_name"], values["email"], values["password"],
                                        values["home_city"])
    audit("user_created", f"{values['role'].capitalize()} {user.full_name} created.", actor=current_user)
    db.session.commit()
    return jsonify(user=user.to_dict(), message="User created."), 201


@bp.patch("/users/<int:user_id>")
@api_admin_required
def update_user(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        raise ApiError("User not found.", 404)
    data = _payload()
    if "is_active" in data:
        if user.id == current_user.id:
            raise ApiError("You cannot deactivate your own account.", 409)
        user.is_active_flag = bool(data["is_active"])
        audit("user_status", f"{user.full_name} {'activated' if user.is_active_flag else 'deactivated'}.",
              "info" if user.is_active_flag else "warning", current_user)
    if "full_name" in data:
        name, error = v.clean_name(data.get("full_name"), "Full name")
        _fail_if({"full_name": error} if error else {})
        user.full_name = name
    if data.get("unlock"):
        user.locked_until, user.failed_logins = None, 0
    db.session.commit()
    return jsonify(user=user.to_dict(), message="User updated.")


@bp.delete("/users/<int:user_id>")
@api_admin_required
def delete_user(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        raise ApiError("User not found.", 404)
    if user.id == current_user.id:
        raise ApiError("You cannot delete your own account.", 409)
    if user.is_admin and User.query.filter_by(role=User.ROLE_ADMIN).count() <= 1:
        raise ApiError("At least one administrator must remain.", 409)
    audit("user_deleted", f"{user.role.capitalize()} {user.full_name} deleted with their data.",
          "warning", current_user)
    db.session.delete(user)
    db.session.commit()
    return "", 204


# ------------------------------------------------------------------ transactions
@bp.post("/transactions/<reference>/block")
@api_admin_required
def block_transaction(reference):
    txn = Transaction.query.filter_by(reference=reference).first()
    if txn is None:
        raise ApiError("Transaction not found.", 404)
    if not pipeline.cancel_pending(txn, actor=current_user):
        raise ApiError("Only transactions awaiting OTP can be blocked.", 409)
    return jsonify(transaction=txn.to_dict(include_owner=True), message="Transaction blocked.")


# ----------------------------------------------------------------------- reports
@bp.post("/reports")
@api_admin_required
def create_report():
    data = _payload()
    values, errors = v.collect(
        fmt=v.clean_choice(data.get("fmt"), ("pdf", "csv"), "format"),
        date_from=v.clean_date(data.get("date_from"), "From"),
        date_to=v.clean_date(data.get("date_to"), "To"),
    )
    status = data.get("status") or ""
    if status and status not in Transaction.STATUSES:
        errors["status"] = "Choose a valid status."
    if not errors:
        if values["date_from"] > values["date_to"]:
            errors["date_to"] = "End date must be on or after the start date."
        elif values["date_to"] - values["date_from"] > timedelta(days=366):
            errors["date_to"] = "Choose a period of one year or less."
    _fail_if(errors)
    report = report_service.generate(values["fmt"], values["date_from"], values["date_to"],
                                     status or None, current_user)
    return jsonify(report=report.to_dict(), message="Report generated."), 201


@bp.delete("/reports/<int:report_id>")
@api_admin_required
def delete_report(report_id):
    report = db.session.get(Report, report_id)
    if report is None:
        raise ApiError("Report not found.", 404)
    try:
        (Path(current_app.config["REPORT_DIR"]) / report.stored_path).unlink(missing_ok=True)
    except PermissionError as exc:  # Windows keeps a file locked while it is being downloaded
        raise ApiError("The report file is in use. Try again in a moment.", 409) from exc
    db.session.delete(report)
    db.session.commit()
    return "", 204
