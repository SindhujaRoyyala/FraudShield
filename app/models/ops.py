from ..extensions import db
from ..utils.timeutil import iso, utcnow


class Notification(db.Model):
    """In-app message for a customer: fraud alerts, OTPs and outcomes."""

    __tablename__ = "notifications"

    KIND_FRAUD_ALERT = "fraud_alert"
    KIND_OTP = "otp"
    KIND_APPROVED = "approved"
    KIND_BLOCKED = "blocked"
    KIND_INFO = "info"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id", ondelete="CASCADE"), index=True
    )
    kind = db.Column(db.String(16), nullable=False, default=KIND_INFO)
    title = db.Column(db.String(120), nullable=False)
    body = db.Column(db.String(400), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    email_status = db.Column(db.String(12), nullable=False, default="not_sent")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="notifications")
    transaction = db.relationship("Transaction")

    def to_dict(self):
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "body": self.body,
            "is_read": self.is_read,
            "transaction_reference": self.transaction.reference if self.transaction else None,
            "created_at": iso(self.created_at),
        }


class ModelRun(db.Model):
    """One training run of the Random Forest classifier and its measured metrics."""

    __tablename__ = "model_runs"

    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.String(24), nullable=False, unique=True)
    algorithm = db.Column(db.String(40), nullable=False, default="RandomForestClassifier")
    dataset_id = db.Column(db.Integer, db.ForeignKey("datasets.id", ondelete="SET NULL"))
    dataset_label = db.Column(db.String(160), nullable=False)
    rows_total = db.Column(db.Integer, nullable=False)
    fraud_rate = db.Column(db.Float, nullable=False)
    params = db.Column(db.JSON, nullable=False)
    metrics = db.Column(db.JSON, nullable=False)
    threshold = db.Column(db.Float, nullable=False)
    artifact_path = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)
    training_seconds = db.Column(db.Float)
    trained_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    dataset = db.relationship("Dataset", back_populates="runs")
    trained_by = db.relationship("User")

    def to_dict(self, full=False):
        data = {
            "id": self.id,
            "version": self.version,
            "algorithm": self.algorithm,
            "dataset_label": self.dataset_label,
            "rows_total": self.rows_total,
            "fraud_rate": self.fraud_rate,
            "threshold": self.threshold,
            "is_active": self.is_active,
            "training_seconds": self.training_seconds,
            "created_at": iso(self.created_at),
            "summary": {
                k: self.metrics.get("test", {}).get(k)
                for k in ("accuracy", "precision", "recall", "f1", "pr_auc", "roc_auc")
            },
        }
        if full:
            data["metrics"] = self.metrics
            data["params"] = self.params
        return data


class Dataset(db.Model):
    """A training dataset: generated synthetically or uploaded by an admin."""

    __tablename__ = "datasets"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    kind = db.Column(db.String(12), nullable=False)  # synthetic | uploaded
    stored_path = db.Column(db.String(255), nullable=False)
    rows = db.Column(db.Integer, nullable=False)
    fraud_rows = db.Column(db.Integer, nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False, default=0)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    runs = db.relationship("ModelRun", back_populates="dataset")
    uploaded_by = db.relationship("User")

    @property
    def fraud_rate(self):
        return self.fraud_rows / self.rows if self.rows else 0.0

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "rows": self.rows,
            "fraud_rows": self.fraud_rows,
            "fraud_rate": self.fraud_rate,
            "size_bytes": self.size_bytes,
            "created_at": iso(self.created_at),
            "runs": len(self.runs),
        }


class Report(db.Model):
    """A generated fraud-monitoring report (PDF or CSV) kept for download."""

    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    fmt = db.Column(db.String(4), nullable=False)
    date_from = db.Column(db.Date, nullable=False)
    date_to = db.Column(db.Date, nullable=False)
    status_filter = db.Column(db.String(16))
    row_count = db.Column(db.Integer, nullable=False, default=0)
    stored_path = db.Column(db.String(255), nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    created_by = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "fmt": self.fmt,
            "date_from": self.date_from.isoformat(),
            "date_to": self.date_to.isoformat(),
            "status_filter": self.status_filter,
            "row_count": self.row_count,
            "created_at": iso(self.created_at),
            "created_by": self.created_by.full_name if self.created_by else "—",
        }


class AuditLog(db.Model):
    """Append-only activity trail shown in the admin activity feed."""

    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    action = db.Column(db.String(40), nullable=False, index=True)
    detail = db.Column(db.String(300), nullable=False)
    level = db.Column(db.String(10), nullable=False, default="info")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    actor = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "action": self.action,
            "detail": self.detail,
            "level": self.level,
            "actor": self.actor.full_name if self.actor else "System",
            "created_at": iso(self.created_at),
        }
