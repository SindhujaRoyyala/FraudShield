"""Fraud-monitoring report generation (CSV and PDF)."""
import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import current_app
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..extensions import db
from ..models import Report, Transaction
from ..utils.formatting import percent, titleize
from ..utils.timeutil import utcnow
from . import stats

PDF_ROW_LIMIT = 400
COLUMNS = [
    ("Reference", lambda t: t.reference),
    ("Created (UTC)", lambda t: t.created_at.strftime("%Y-%m-%d %H:%M:%S")),
    ("Customer", lambda t: t.account.user.full_name),
    ("Counterparty", lambda t: t.counterparty_name),
    ("Amount", lambda t: f"{t.amount:.2f}"),
    ("Type", lambda t: titleize(t.txn_type)),
    ("Channel", lambda t: t.channel),
    ("Prediction", lambda t: titleize(t.prediction or "")),
    ("Fraud probability", lambda t: f"{t.fraud_probability:.4f}" if t.fraud_probability is not None else ""),
    ("Status", lambda t: titleize(t.status)),
    ("Verification", lambda t: titleize(t.verification_status)),
    ("Source", lambda t: t.source),
]
INK, MUTED, LINE = colors.HexColor("#0E1512"), colors.HexColor("#5B665F"), colors.HexColor("#DAD8CF")


def _rupees(value: float) -> str:
    # The built-in PDF fonts have no rupee glyph, so reports spell the currency out.
    return f"INR {value:,.2f}"


def generate(fmt: str, date_from: date, date_to: date, status: str | None, user) -> Report:
    start = datetime.combine(date_from, datetime.min.time())
    end = datetime.combine(date_to, datetime.min.time()) + timedelta(days=1)
    query = stats.scored_query("all", start, end)
    if status:
        query = query.filter(Transaction.status == status)
    rows = query.order_by(Transaction.created_at.desc()).all()

    report_dir = Path(current_app.config["REPORT_DIR"])
    report_dir.mkdir(parents=True, exist_ok=True)
    name = f"fraud-report-{utcnow():%Y%m%d-%H%M%S}.{fmt}"
    path = report_dir / name
    title = f"Fraud monitoring report · {date_from:%d %b %Y} – {date_to:%d %b %Y}"

    if fmt == "csv":
        _write_csv(path, rows)
    else:
        _write_pdf(path, title, rows, stats.overview("all", start, end), status, user)

    report = Report(
        title=title, fmt=fmt, date_from=date_from, date_to=date_to, status_filter=status or None,
        row_count=len(rows), stored_path=name, created_by_id=user.id,
    )
    db.session.add(report)
    db.session.commit()
    return report


def _write_csv(path: Path, rows) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([label for label, _ in COLUMNS])
        for txn in rows:
            writer.writerow([getter(txn) for _, getter in COLUMNS])


def _write_pdf(path: Path, title: str, rows, overview: dict, status, user) -> None:
    styles = getSampleStyleSheet()
    heading = ParagraphStyle("h", parent=styles["Title"], fontSize=18, textColor=INK, alignment=0,
                             spaceAfter=2)
    meta = ParagraphStyle("m", parent=styles["Normal"], fontSize=9, textColor=MUTED)
    section = ParagraphStyle("s", parent=styles["Heading3"], fontSize=11, textColor=INK, spaceBefore=10)

    document = SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=14 * mm,
                                 rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                                 title=title, author="FraudShield")
    kpis = overview["kpis"]
    story = [
        Paragraph("FraudShield", meta),
        Paragraph(title, heading),
        Paragraph(
            f"Generated {utcnow():%d %b %Y %H:%M} UTC by {user.full_name}"
            + (f" · status filter: {titleize(status)}" if status else ""),
            meta,
        ),
        Paragraph("Summary", section),
    ]
    summary = [
        ["Transactions scored", "Flagged suspicious", "Flag rate", "Auto-approved",
         "Approved after OTP", "Blocked", "Awaiting OTP", "Value blocked", "Avg. detection"],
        [kpis["total"], kpis["flagged"], percent(kpis["flag_rate"]), kpis["auto_approved"],
         kpis["otp_approved"], kpis["blocked"], kpis["pending"], _rupees(kpis["blocked_amount"]),
         f"{kpis['avg_detection_ms']} ms" if kpis["avg_detection_ms"] is not None else "—"],
    ]
    table = Table(summary, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, 0), 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"), ("FONTSIZE", (0, 1), (-1, 1), 12),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story += [table, Paragraph("Transactions", section)]

    if not rows:
        story.append(Paragraph("No scored transactions in this period.", meta))
    else:
        columns = [c for c in COLUMNS if c[0] != "Source"]
        data = [[label for label, _ in columns]]
        for txn in rows[:PDF_ROW_LIMIT]:
            data.append([getter(txn) for _, getter in columns])
        grid = Table(data, repeatRows=1, hAlign="LEFT")
        grid.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 7), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFEDE6")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("ALIGN", (4, 0), (4, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(grid)
        if len(rows) > PDF_ROW_LIMIT:
            story += [Spacer(1, 6), Paragraph(
                f"Showing the {PDF_ROW_LIMIT} most recent of {len(rows)} transactions. "
                "Generate the CSV report for the full list.", meta)]
    document.build(story)
