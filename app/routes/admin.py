"""Fraud-operations console pages (admin only)."""
import csv
import io
from pathlib import Path

from flask import (Blueprint, Response, abort, current_app, render_template, request,
                   send_from_directory, stream_with_context)

from ..extensions import db
from ..models import AuditLog, Dataset, ModelRun, Notification, Report, Transaction, User
from ..services import accounts, fraud_model, listing, pipeline, report_service, simulator, stats
from ..services.features import LABEL_COLUMN, RAW_COLUMNS
from ..utils.decorators import admin_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@admin_required
def overview():
    range_key = request.args.get("range", "24h")
    if range_key not in stats.RANGES:
        range_key = "24h"
    activity = AuditLog.query.order_by(AuditLog.id.desc()).limit(8).all()
    return render_template("pages/admin/overview.html", range_key=range_key, ranges=stats.RANGES,
                           activity=activity, run=fraud_model.active_run())


@bp.get("/transactions")
@admin_required
def transactions():
    pipeline.expire_overdue()
    filters = listing.read_filters(request.args)
    query = listing.apply_filters(
        Transaction.query.filter(Transaction.source != "seed"), filters, admin=True)
    return render_template(
        "pages/admin/transactions.html", page=listing.paginate(query, request.args.get("page")),
        filters=filters, status_filters=listing.STATUS_FILTERS,
        prediction_filters=listing.PREDICTION_FILTERS, source_filters=listing.SOURCE_FILTERS,
        active_filters=listing.active_filter_count(filters),
    )


@bp.get("/transactions/export.csv")
@admin_required
def export_transactions():
    """Stream the currently filtered transaction list as CSV."""
    filters = listing.read_filters(request.args)
    query = listing.apply_filters(
        Transaction.query.filter(Transaction.source != "seed"), filters, admin=True)

    def rows():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([label for label, _ in report_service.COLUMNS])
        for txn in query.yield_per(200):
            writer.writerow([getter(txn) for _, getter in report_service.COLUMNS])
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()

    return Response(stream_with_context(rows()), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=fraudshield-transactions.csv"})


@bp.get("/transactions/<reference>")
@admin_required
def transaction_detail(reference):
    pipeline.expire_overdue()
    txn = Transaction.query.filter_by(reference=reference).first() or abort(404)
    notes = Notification.query.filter_by(transaction_id=txn.id).order_by(Notification.id).all()
    return render_template("pages/admin/transaction_detail.html", txn=txn, notes=notes,
                           feature_help=RAW_COLUMNS)


@bp.get("/stream")
@admin_required
def stream():
    return render_template(
        "pages/admin/stream.html", simulator=simulator.status(),
        personas=User.query.filter_by(is_simulated=True).count(),
    )


@bp.get("/model")
@admin_required
def model():
    runs = ModelRun.query.order_by(ModelRun.id.desc()).all()
    datasets = Dataset.query.order_by(Dataset.id.desc()).all()
    return render_template("pages/admin/model.html", run=fraud_model.active_run(), runs=runs,
                           datasets=datasets, raw_columns=RAW_COLUMNS, label_column=LABEL_COLUMN,
                           max_upload_mb=current_app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024))


@bp.get("/datasets/template.csv")
@admin_required
def dataset_template():
    """A header-plus-examples CSV showing the schema an uploaded dataset must follow."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(list(RAW_COLUMNS) + [LABEL_COLUMN])
    writer.writerow([2450.00, 0.98, 0.04, 0, 2, 380.5, 812, 14, 0, 0, 0, "mobile", "transfer", 0])
    writer.writerow([185000.00, 9.4, 0.82, 2, 3, 3.2, 640, 2, 1, 1, 1, "web", "transfer", 1])
    return Response(buffer.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=fraudshield-dataset-template.csv"})


@bp.get("/users")
@admin_required
def users():
    search = " ".join((request.args.get("q") or "").split())[:80]
    role = request.args.get("role", "")
    query = User.query
    if search:
        like = f"%{search}%"
        query = query.filter(User.full_name.ilike(like) | User.email.ilike(like))
    if role in (User.ROLE_ADMIN, User.ROLE_CUSTOMER):
        query = query.filter_by(role=role, is_simulated=False)
    elif role == "simulated":
        query = query.filter_by(is_simulated=True)
    else:
        role = ""
    page = listing.paginate(query.order_by(User.created_at.desc(), User.id.desc()),
                            request.args.get("page"))
    return render_template("pages/admin/users.html", page=page, search=search, role=role,
                           cities=accounts.CITIES)


@bp.get("/reports")
@admin_required
def reports():
    items = Report.query.order_by(Report.id.desc()).all()
    return render_template("pages/admin/reports.html", reports=items,
                           status_filters=listing.STATUS_FILTERS)


@bp.get("/reports/<int:report_id>/download")
@admin_required
def download_report(report_id):
    report = db.get_or_404(Report, report_id)
    directory = Path(current_app.config["REPORT_DIR"])
    if not (directory / report.stored_path).is_file():
        abort(404)
    return send_from_directory(directory, report.stored_path, as_attachment=True)
