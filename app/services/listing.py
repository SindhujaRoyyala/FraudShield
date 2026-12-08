"""Search, filter and pagination for transaction lists (customer and admin)."""
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import or_

from ..models import Account, Transaction, User
from ..utils import validators as v

STATUS_FILTERS = [("", "All statuses"), ("approved", "Approved"), ("pending_otp", "Awaiting OTP"),
                  ("blocked", "Blocked"), ("failed", "Failed"), ("queued", "Queued")]
PREDICTION_FILTERS = [("", "All predictions"), ("non_fraud", "Non-fraud"), ("suspicious", "Suspicious")]
SOURCE_FILTERS = [("", "All sources"), ("app", "Banking app"), ("simulator", "Simulator")]


def read_filters(args) -> dict:
    """Normalise query-string filters, silently dropping invalid values."""
    date_from, _ = v.clean_date(args.get("from"), "From")
    date_to, _ = v.clean_date(args.get("to"), "To")
    pick = lambda key, options: args.get(key, "") if args.get(key, "") in dict(options) else ""  # noqa: E731
    return {
        "q": " ".join((args.get("q") or "").split())[:80],
        "status": pick("status", STATUS_FILTERS),
        "prediction": pick("prediction", PREDICTION_FILTERS),
        "source": pick("source", SOURCE_FILTERS),
        "from": date_from,
        "to": date_to,
    }


def apply_filters(query, filters: dict, admin: bool = False):
    if filters["q"]:
        like = f"%{filters['q']}%"
        conditions = [Transaction.reference.ilike(like), Transaction.counterparty_name.ilike(like),
                      Transaction.note.ilike(like)]
        if admin:
            query = query.join(Account, Transaction.account_id == Account.id).join(
                User, Account.user_id == User.id)
            conditions += [User.full_name.ilike(like), Account.account_number.ilike(like)]
        query = query.filter(or_(*conditions))
    if filters["status"]:
        query = query.filter(Transaction.status == filters["status"])
    if filters["prediction"]:
        query = query.filter(Transaction.prediction == filters["prediction"])
    if filters["source"]:
        query = query.filter(Transaction.source == filters["source"])
    if filters["from"]:
        query = query.filter(Transaction.created_at >= datetime.combine(filters["from"], datetime.min.time()))
    if filters["to"]:
        query = query.filter(
            Transaction.created_at < datetime.combine(filters["to"], datetime.min.time()) + timedelta(days=1))
    return query.order_by(Transaction.created_at.desc(), Transaction.id.desc())


def paginate(query, page_arg):
    try:
        page = max(int(page_arg or 1), 1)
    except ValueError:
        page = 1
    return query.paginate(page=page, per_page=current_app.config["PAGE_SIZE"], error_out=False)


def active_filter_count(filters: dict) -> int:
    return sum(1 for value in filters.values() if value)
