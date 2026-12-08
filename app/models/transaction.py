from ..extensions import db
from ..utils.timeutil import iso, utcnow


class Transaction(db.Model):
    """One bank transaction travelling through the detection pipeline.

    Lifecycle:  queued -> (stream) -> approved
                                   -> pending_otp -> approved | blocked
                                   -> failed
    """

    __tablename__ = "transactions"

    STATUS_QUEUED = "queued"
    STATUS_PENDING_OTP = "pending_otp"
    STATUS_APPROVED = "approved"
    STATUS_BLOCKED = "blocked"
    STATUS_FAILED = "failed"
    STATUSES = (STATUS_QUEUED, STATUS_PENDING_OTP, STATUS_APPROVED, STATUS_BLOCKED, STATUS_FAILED)

    PREDICTION_LEGIT = "non_fraud"
    PREDICTION_FRAUD = "suspicious"

    VERIFY_NOT_REQUIRED = "not_required"
    VERIFY_PENDING = "pending"
    VERIFY_VERIFIED = "verified"
    VERIFY_FAILED = "failed"
    VERIFY_EXPIRED = "expired"

    TYPES = ("transfer", "bill_payment", "merchant_payment", "cash_withdrawal")
    CHANNELS = ("mobile", "web", "atm", "pos")

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), nullable=False, unique=True, index=True)
    account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    beneficiary_id = db.Column(db.Integer, db.ForeignKey("beneficiaries.id", ondelete="SET NULL"))
    counterparty_name = db.Column(db.String(120), nullable=False)
    counterparty_account = db.Column(db.String(18), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    txn_type = db.Column(db.String(20), nullable=False, default="transfer")
    channel = db.Column(db.String(10), nullable=False, default="web")
    city = db.Column(db.String(60), nullable=False)
    device_fingerprint = db.Column(db.String(64))
    note = db.Column(db.String(140))
    source = db.Column(db.String(12), nullable=False, default="app")  # app | simulator | seed
    # Scenario the stream simulator intended (its ground truth); NULL for real app traffic.
    sim_is_fraud = db.Column(db.Boolean)

    status = db.Column(db.String(16), nullable=False, default=STATUS_QUEUED, index=True)
    prediction = db.Column(db.String(12), index=True)
    fraud_probability = db.Column(db.Float)
    threshold = db.Column(db.Float)
    verification_status = db.Column(db.String(14), nullable=False, default=VERIFY_NOT_REQUIRED)
    decision_reason = db.Column(db.String(160))
    features = db.Column(db.JSON)
    risk_factors = db.Column(db.JSON)
    model_run_id = db.Column(db.Integer, db.ForeignKey("model_runs.id", ondelete="SET NULL"))

    stream_backend = db.Column(db.String(10))
    stream_partition = db.Column(db.Integer)
    stream_offset = db.Column(db.Integer)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    processed_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)

    account = db.relationship(
        "Account", backref=db.backref("transactions", lazy="dynamic", passive_deletes=True)
    )
    beneficiary = db.relationship("Beneficiary")
    model_run = db.relationship("ModelRun")
    otp_challenges = db.relationship(
        "OtpChallenge",
        back_populates="transaction",
        cascade="all, delete-orphan",
        order_by="OtpChallenge.id",
    )

    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_transactions_amount"),
        db.Index("ix_transactions_account_created", "account_id", "created_at"),
    )

    @property
    def active_challenge(self):
        return self.otp_challenges[-1] if self.otp_challenges else None

    @property
    def detection_ms(self):
        if not self.processed_at:
            return None
        return max(int((self.processed_at - self.created_at).total_seconds() * 1000), 0)

    @property
    def is_final(self):
        return self.status in (self.STATUS_APPROVED, self.STATUS_BLOCKED, self.STATUS_FAILED)

    def to_dict(self, include_owner=False, include_features=False):
        challenge = self.active_challenge
        data = {
            "id": self.id,
            "reference": self.reference,
            "amount": round(self.amount, 2),
            "txn_type": self.txn_type,
            "channel": self.channel,
            "city": self.city,
            "counterparty_name": self.counterparty_name,
            "counterparty_account": "•••• " + self.counterparty_account[-4:],
            "note": self.note,
            "source": self.source,
            "sim_is_fraud": self.sim_is_fraud,
            "status": self.status,
            "prediction": self.prediction,
            "fraud_probability": self.fraud_probability,
            "threshold": self.threshold,
            "verification_status": self.verification_status,
            "decision_reason": self.decision_reason,
            "risk_factors": self.risk_factors or [],
            "stream_backend": self.stream_backend,
            "stream_partition": self.stream_partition,
            "stream_offset": self.stream_offset,
            "detection_ms": self.detection_ms,
            "created_at": iso(self.created_at),
            "processed_at": iso(self.processed_at),
            "completed_at": iso(self.completed_at),
            "otp": challenge.to_public_dict() if challenge else None,
        }
        if include_owner:
            data["customer"] = self.account.user.full_name
            data["account"] = self.account.masked_number
        if include_features:
            data["features"] = self.features or {}
        return data


class OtpChallenge(db.Model):
    """A one-time passcode issued for a suspicious transaction.

    Only an HMAC of the code is stored; the plaintext is handed to the
    notification channel once and never persisted here.
    """

    __tablename__ = "otp_challenges"

    STATUS_PENDING = "pending"
    STATUS_VERIFIED = "verified"
    STATUS_FAILED = "failed"
    STATUS_EXPIRED = "expired"

    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(10), nullable=False, default=STATUS_PENDING, index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=3)
    delivery_channel = db.Column(db.String(10), nullable=False, default="inapp")
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    resolved_at = db.Column(db.DateTime)

    transaction = db.relationship("Transaction", back_populates="otp_challenges")

    @property
    def attempts_left(self):
        return max(self.max_attempts - self.attempts, 0)

    @property
    def seconds_left(self):
        return max(int((self.expires_at - utcnow()).total_seconds()), 0)

    def to_public_dict(self):
        return {
            "status": self.status,
            "attempts": self.attempts,
            "attempts_left": self.attempts_left,
            "max_attempts": self.max_attempts,
            "expires_at": iso(self.expires_at),
            "seconds_left": self.seconds_left if self.status == self.STATUS_PENDING else 0,
            "delivery_channel": self.delivery_channel,
        }
