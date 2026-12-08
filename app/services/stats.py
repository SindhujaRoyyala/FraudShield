"""Aggregations behind the admin dashboard and reports."""
from collections import Counter, OrderedDict
from datetime import datetime, timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import Transaction
from ..utils.timeutil import utcnow

RANGES = OrderedDict(
    [("24h", ("Last 24 hours", timedelta(hours=24))), ("7d", ("Last 7 days", timedelta(days=7))),
     ("30d", ("Last 30 days", timedelta(days=30))), ("all", ("All time", None))]
)

OUTCOMES = OrderedDict(
    [("auto_approved", "Auto-approved"), ("otp_approved", "Approved after OTP"),
     ("blocked", "Blocked"), ("pending", "Awaiting OTP")]
)


def outcome_of(status: str, verification_status: str) -> str | None:
    if status == Transaction.STATUS_APPROVED:
        return "otp_approved" if verification_status == Transaction.VERIFY_VERIFIED else "auto_approved"
    if status == Transaction.STATUS_BLOCKED:
        return "blocked"
    if status == Transaction.STATUS_PENDING_OTP:
        return "pending"
    return None


def scored_query(range_key: str = "all", start: datetime | None = None, end: datetime | None = None):
    """Transactions that went through the model (seeded history is excluded)."""
    query = Transaction.query.filter(Transaction.prediction.isnot(None))
    delta = RANGES.get(range_key, RANGES["all"])[1]
    if delta is not None:
        query = query.filter(Transaction.created_at >= utcnow() - delta)
    if start is not None:
        query = query.filter(Transaction.created_at >= start)
    if end is not None:
        query = query.filter(Transaction.created_at < end)
    return query


def overview(range_key: str = "24h", start=None, end=None, tz_offset_minutes: int = 0) -> dict:
    query = scored_query(range_key, start, end)
    rows = query.with_entities(
        Transaction.created_at, Transaction.status, Transaction.verification_status,
        Transaction.amount, Transaction.fraud_probability, Transaction.prediction,
        Transaction.channel, Transaction.sim_is_fraud,
    ).all()

    outcomes = Counter()
    histogram = [0] * 10
    channels: dict[str, list[int]] = {c: [0, 0] for c in Transaction.CHANNELS}
    confusion = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    blocked_amount = 0.0
    flagged = 0
    for row in rows:
        outcome = outcome_of(row.status, row.verification_status)
        if outcome:
            outcomes[outcome] += 1
        is_flagged = row.prediction == Transaction.PREDICTION_FRAUD
        flagged += is_flagged
        if row.status == Transaction.STATUS_BLOCKED:
            blocked_amount += row.amount
        if row.fraud_probability is not None:
            histogram[min(int(row.fraud_probability * 10), 9)] += 1
        channels[row.channel][0] += 1
        channels[row.channel][1] += is_flagged
        if row.sim_is_fraud is not None:
            key = ("t" if row.sim_is_fraud == is_flagged else "f") + ("p" if is_flagged else "n")
            confusion[key] += 1

    latency = query.with_entities(
        func.avg((func.julianday(Transaction.processed_at) - func.julianday(Transaction.created_at))
                 * 86400000.0)
    ).scalar()

    total = len(rows)
    return {
        "range": range_key,
        "kpis": {
            "total": total,
            "flagged": flagged,
            "flag_rate": flagged / total if total else None,
            "auto_approved": outcomes["auto_approved"],
            "otp_approved": outcomes["otp_approved"],
            "blocked": outcomes["blocked"],
            "pending": outcomes["pending"],
            "blocked_amount": round(blocked_amount, 2),
            "avg_detection_ms": round(latency) if latency is not None else None,
        },
        "outcomes": [{"key": k, "label": v, "count": outcomes[k]} for k, v in OUTCOMES.items()],
        "timeseries": _timeseries(rows, range_key, tz_offset_minutes),
        "risk_histogram": [
            {"bucket": f"{i * 10}–{i * 10 + 10}%", "count": count} for i, count in enumerate(histogram)
        ],
        "channels": [
            {"channel": c, "total": t, "flagged": f, "flag_rate": f / t if t else None}
            for c, (t, f) in channels.items()
        ],
        "sim_confusion": confusion if sum(confusion.values()) else None,
    }


def _timeseries(rows, range_key: str, tz_offset_minutes: int) -> dict:
    """Outcome counts per hour (24h range) or per day, in the viewer's local time."""
    hourly = range_key == "24h"
    shift = timedelta(minutes=tz_offset_minutes)
    now_local = utcnow() + shift

    if hourly:
        start = now_local.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        buckets = [start + timedelta(hours=i) for i in range(24)]
        fmt, step = "%H:00", timedelta(hours=1)
    else:
        if range_key == "all" and rows:
            first = min(r.created_at for r in rows) + shift
            days = min(max((now_local.date() - first.date()).days + 1, 7), 90)
        else:
            days = {"7d": 7, "30d": 30}.get(range_key, 7)
        start = datetime.combine(now_local.date(), datetime.min.time()) - timedelta(days=days - 1)
        buckets = [start + timedelta(days=i) for i in range(days)]
        fmt, step = "%d %b", timedelta(days=1)

    series = {key: [0] * len(buckets) for key in ("auto_approved", "otp_approved", "blocked")}
    for row in rows:
        outcome = outcome_of(row.status, row.verification_status)
        if outcome not in series:
            continue
        index = int((row.created_at + shift - start) / step)
        if 0 <= index < len(buckets):
            series[outcome][index] += 1
    return {"labels": [b.strftime(fmt) for b in buckets], "series": series,
            "granularity": "hour" if hourly else "day"}


def customer_summary(account) -> dict:
    """Small roll-up for the customer dashboard."""
    base = Transaction.query.filter_by(account_id=account.id)
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = (
        db.session.query(func.coalesce(func.sum(Transaction.amount), 0.0))
        .filter(Transaction.account_id == account.id,
                Transaction.status == Transaction.STATUS_APPROVED,
                Transaction.created_at >= month_start)
        .scalar()
    )
    return {
        "spent_this_month": float(spent),
        "approved": base.filter_by(status=Transaction.STATUS_APPROVED).count(),
        "blocked": base.filter_by(status=Transaction.STATUS_BLOCKED).count(),
        "pending": base.filter_by(status=Transaction.STATUS_PENDING_OTP).count(),
    }
