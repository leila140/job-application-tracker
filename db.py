from datetime import date, timedelta

import sqlite3
from pathlib import Path

from flask import g

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tracker.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"

STATUSES = ["planned", "sent", "interview", "rejected", "offer"]
DEFAULT_FOLLOWUP_DAYS = 14


def _sample_rows():
    today = date.today()

    def days_ago(n):
        return (today - timedelta(days=n)).isoformat()

    return [
        ("Acme GmbH", "Backend Developer", "Berlin", "https://example.com/jobs/1",
         days_ago(21), "sent", "Anna Schmidt", "anna@acme.example",
         "Applied online. No answer yet."),
        ("TechCorp", "Data Analyst", "Munich", "https://example.com/jobs/2",
         days_ago(10), "interview", "Lukas Meyer", "lukas@techcorp.example",
         "First interview scheduled for Friday."),
        ("StartupXYZ", "Python Engineer", "Remote", "https://example.com/jobs/3",
         days_ago(3), "sent", None, None, "Applied via LinkedIn."),
        ("BigBank AG", "Software Developer", "Frankfurt", "https://example.com/jobs/4",
         days_ago(30), "rejected", None, None, "Rejected after screening."),
        ("CloudNine", "DevOps Engineer", "Hamburg", "https://example.com/jobs/5",
         days_ago(1), "planned", None, None, "Prepare CV and cover letter."),
        ("FinTech Ltd", "Full-Stack Developer", "Cologne", "https://example.com/jobs/6",
         days_ago(40), "offer", "Sarah Klein", "sarah@fintech.example",
         "Offer received."),
    ]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_columns(db):
    columns = {row["name"] for row in db.execute("PRAGMA table_info(applications)")}
    for name, col_type in (("contact_name", "TEXT"), ("contact_email", "TEXT")):
        if name not in columns:
            db.execute(f"ALTER TABLE applications ADD COLUMN {name} {col_type}")
    db.commit()


def get_setting(db, key, default=None):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(db, key, value):
    db.execute(
        """INSERT INTO settings (key, value) VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (key, str(value)),
    )
    db.commit()


def get_followup_days(db):
    raw = get_setting(db, "followup_days", str(DEFAULT_FOLLOWUP_DAYS))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_FOLLOWUP_DAYS
    return value if value > 0 else DEFAULT_FOLLOWUP_DAYS


def init_db():
    db = get_db()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        db.executescript(f.read())
    db.commit()

    _ensure_columns(db)
    db.execute(
        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
        ("followup_days", str(DEFAULT_FOLLOWUP_DAYS)),
    )
    db.commit()

    count = db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    if count == 0:
        db.executemany(
            """INSERT INTO applications
                   (company, position, city, link, applied_date, status,
                    contact_name, contact_email, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            _sample_rows(),
        )
        db.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()
