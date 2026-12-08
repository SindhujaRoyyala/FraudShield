from ..extensions import db
from ..utils.timeutil import iso, utcnow


class Account(db.Model):
    """A customer's bank account inside the simulated banking application."""

    __tablename__ = "accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    account_number = db.Column(db.String(16), nullable=False, unique=True, index=True)
    ifsc = db.Column(db.String(11), nullable=False, default="FSHD0000001")
    balance = db.Column(db.Float, nullable=False, default=0.0)
    home_city = db.Column(db.String(60), nullable=False)
    opened_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="account")

    __table_args__ = (db.CheckConstraint("balance >= 0", name="ck_accounts_balance"),)

    @property
    def masked_number(self):
        return "•••• " + self.account_number[-4:]

    @property
    def age_days(self):
        return max((utcnow() - self.opened_at).days, 0)


class Beneficiary(db.Model):
    """A saved payee. ``is_verified`` flips once a payment to them completes."""

    __tablename__ = "beneficiaries"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(120), nullable=False)
    account_number = db.Column(db.String(18), nullable=False)
    bank_name = db.Column(db.String(80), nullable=False)
    nickname = db.Column(db.String(40))
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="beneficiaries")

    __table_args__ = (
        db.UniqueConstraint("user_id", "account_number", name="uq_beneficiary_account"),
    )

    @property
    def masked_number(self):
        return "•••• " + self.account_number[-4:]

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "account_number": self.account_number,
            "masked_number": self.masked_number,
            "bank_name": self.bank_name,
            "nickname": self.nickname,
            "is_verified": self.is_verified,
            "created_at": iso(self.created_at),
        }


class Device(db.Model):
    """A browser/device the customer has used. Unknown devices are a risk signal."""

    __tablename__ = "devices"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fingerprint = db.Column(db.String(64), nullable=False)
    label = db.Column(db.String(120), nullable=False)
    is_trusted = db.Column(db.Boolean, nullable=False, default=False)
    first_seen_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_seen_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="devices")

    __table_args__ = (
        db.UniqueConstraint("user_id", "fingerprint", name="uq_device_fingerprint"),
    )
