"""Feature schema shared by training and real-time scoring.

A transaction is described by the RAW columns below (this is also the CSV
schema an admin uploads). ``to_matrix`` turns raw rows into the model matrix.
Cyclic hour encoding and the late-night flag follow the feature engineering
of the base paper (Hour_Sin / Hour_Cos / Is_Late_Night).
"""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ..models import Transaction
from ..utils.timeutil import utcnow

CHANNELS = list(Transaction.CHANNELS)
TXN_TYPES = list(Transaction.TYPES)
LABEL_COLUMN = "is_fraud"
MINUTES_CAP = 10080.0  # one week

RAW_COLUMNS = {
    "amount": "Transaction amount",
    "amount_to_avg_ratio": "Amount ÷ customer's average past amount (1.0 when no history)",
    "balance_ratio": "Amount ÷ balance available before the transaction",
    "txn_count_1h": "Customer's transactions in the previous hour",
    "txn_count_24h": "Customer's transactions in the previous 24 hours",
    "minutes_since_last_txn": "Minutes since the customer's previous transaction (max 10080)",
    "account_age_days": "Days since the account was opened",
    "hour": "Local hour of day, 0–23",
    "is_new_beneficiary": "1 if the customer has never paid this beneficiary",
    "is_new_device": "1 if the device is not yet trusted for this customer",
    "is_location_mismatch": "1 if the transaction city differs from the home city",
    "channel": "One of: " + ", ".join(CHANNELS),
    "txn_type": "One of: " + ", ".join(TXN_TYPES),
}

NUMERIC_RAW = [c for c in RAW_COLUMNS if c not in ("channel", "txn_type")]

MODEL_FEATURES = (
    [
        "log_amount",
        "log_amount_ratio",
        "balance_ratio",
        "txn_count_1h",
        "txn_count_24h",
        "log_minutes_since_last",
        "account_age_days",
        "hour_sin",
        "hour_cos",
        "is_late_night",
        "is_new_beneficiary",
        "is_new_device",
        "is_location_mismatch",
    ]
    + [f"channel_{c}" for c in CHANNELS]
    + [f"type_{t}" for t in TXN_TYPES]
)

FEATURE_LABELS = {
    "log_amount": "Transaction amount",
    "log_amount_ratio": "Amount vs. usual",
    "balance_ratio": "Share of balance used",
    "txn_count_1h": "Transactions, last hour",
    "txn_count_24h": "Transactions, last 24 h",
    "log_minutes_since_last": "Time since last transaction",
    "account_age_days": "Account age",
    "hour_sin": "Hour of day (sin)",
    "hour_cos": "Hour of day (cos)",
    "is_late_night": "Late-night flag",
    "is_new_beneficiary": "New beneficiary",
    "is_new_device": "Unrecognised device",
    "is_location_mismatch": "Location mismatch",
    **{f"channel_{c}": f"Channel: {c}" for c in CHANNELS},
    **{f"type_{t}": "Type: " + t.replace("_", " ") for t in TXN_TYPES},
}


def to_matrix(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw feature rows -> model matrix with a fixed column order."""
    hour = raw["hour"].astype(float)
    out = pd.DataFrame(
        {
            "log_amount": np.log1p(raw["amount"].astype(float)),
            "log_amount_ratio": np.log1p(raw["amount_to_avg_ratio"].astype(float)),
            "balance_ratio": raw["balance_ratio"].astype(float).clip(0, 1.5),
            "txn_count_1h": raw["txn_count_1h"].astype(float),
            "txn_count_24h": raw["txn_count_24h"].astype(float),
            "log_minutes_since_last": np.log1p(
                raw["minutes_since_last_txn"].astype(float).clip(0, MINUTES_CAP)
            ),
            "account_age_days": raw["account_age_days"].astype(float),
            "hour_sin": np.sin(2 * np.pi * hour / 24),
            "hour_cos": np.cos(2 * np.pi * hour / 24),
            "is_late_night": (hour < 5).astype(float),
            "is_new_beneficiary": raw["is_new_beneficiary"].astype(float),
            "is_new_device": raw["is_new_device"].astype(float),
            "is_location_mismatch": raw["is_location_mismatch"].astype(float),
        },
        index=raw.index,
    )
    for channel in CHANNELS:
        out[f"channel_{channel}"] = (raw["channel"] == channel).astype(float)
    for txn_type in TXN_TYPES:
        out[f"type_{txn_type}"] = (raw["txn_type"] == txn_type).astype(float)
    return out[MODEL_FEATURES]


def build_raw_features(txn: Transaction, now_local: datetime | None = None) -> dict:
    """Compute the raw feature row for a live transaction from stored history."""
    from ..models import Device  # local import keeps module import order simple

    account = txn.account
    history = Transaction.query.filter(
        Transaction.account_id == account.id, Transaction.id != txn.id
    )
    approved = history.filter(Transaction.status == Transaction.STATUS_APPROVED)

    amounts = [row.amount for row in approved.with_entities(Transaction.amount)]
    average = sum(amounts) / len(amounts) if amounts else None

    reference_time = txn.created_at or utcnow()
    count_1h = history.filter(
        Transaction.created_at >= reference_time - timedelta(hours=1),
        Transaction.created_at <= reference_time,
    ).count()
    count_24h = history.filter(
        Transaction.created_at >= reference_time - timedelta(hours=24),
        Transaction.created_at <= reference_time,
    ).count()
    previous = (
        history.filter(Transaction.created_at <= reference_time)
        .order_by(Transaction.created_at.desc())
        .first()
    )
    minutes_since = (
        min((reference_time - previous.created_at).total_seconds() / 60.0, MINUTES_CAP)
        if previous
        else MINUTES_CAP
    )

    paid_before = (
        approved.filter(Transaction.counterparty_account == txn.counterparty_account).count() > 0
    )
    device = (
        Device.query.filter_by(user_id=account.user_id, fingerprint=txn.device_fingerprint).first()
        if txn.device_fingerprint
        else None
    )
    local_hour = (now_local or datetime.now()).hour

    return {
        "amount": round(float(txn.amount), 2),
        "amount_to_avg_ratio": round(txn.amount / average, 4) if average else 1.0,
        "balance_ratio": round(min(txn.amount / account.balance, 1.5), 4)
        if account.balance > 0
        else 1.5,
        "txn_count_1h": count_1h,
        "txn_count_24h": count_24h,
        "minutes_since_last_txn": round(minutes_since, 2),
        "account_age_days": account.age_days,
        "hour": local_hour,
        "is_new_beneficiary": 0 if paid_before else 1,
        "is_new_device": 0 if (device and device.is_trusted) else 1,
        "is_location_mismatch": 0 if txn.city.lower() == account.home_city.lower() else 1,
        "channel": txn.channel,
        "txn_type": txn.txn_type,
    }


def risk_indicators(raw: dict, city: str = "", home_city: str = "") -> list[str]:
    """Plain-language risk indicators read straight off the feature values.

    These explain *what is unusual* for the alert message; the fraud decision
    itself comes only from the Random Forest probability.
    """
    reasons = []
    ratio = raw["amount_to_avg_ratio"]
    if ratio >= 3:
        reasons.append(f"Amount is {ratio:.1f}× your usual transaction")
    if raw["balance_ratio"] >= 0.5:
        reasons.append(f"Uses {min(raw['balance_ratio'], 1) * 100:.0f}% of the available balance")
    if raw["txn_count_1h"] >= 3:
        reasons.append(f"{raw['txn_count_1h']} other transactions in the last hour")
    elif raw["minutes_since_last_txn"] < 5:
        reasons.append("Less than 5 minutes since the previous transaction")
    if raw["is_new_beneficiary"]:
        reasons.append("First payment to this beneficiary")
    if raw["is_new_device"]:
        reasons.append("Sent from an unrecognised device")
    if raw["is_location_mismatch"]:
        where = f" ({city} vs. home city {home_city})" if city and home_city else ""
        reasons.append("Location differs from the usual one" + where)
    if raw["hour"] < 5:
        reasons.append("Late-night transaction (before 05:00)")
    if raw["account_age_days"] < 30:
        reasons.append(f"Account opened {raw['account_age_days']} day(s) ago")
    return reasons
