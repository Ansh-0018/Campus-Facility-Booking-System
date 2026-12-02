
import sqlite3
from pathlib import Path

from flask import g
from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "campus_booking.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    db.executescript(schema)

    users = [
        (
            "admin", "System Administrator", "admin",
            generate_password_hash("Admin@123"), 1
        ),
        (
            "student", "Demo Student", "student",
            generate_password_hash("Student@123"), 1
        ),
    ]

    for username, name, role, password_hash, is_active in users:
        db.execute("""
            INSERT OR IGNORE INTO users
                (username, name, role, password_hash, is_active)
            VALUES (?, ?, ?, ?, ?)
        """, (username, name, role, password_hash, is_active))

    facilities = [
        ("Seminar Hall", "Hall", 100, 1, "Available", 0),
        ("Computer Lab 1", "Lab", 40, 1, "Available", 1),
        ("Project Room", "Room", 20, 1, "Available", 0),
        ("Projector Kit", "Equipment", 1, 1, "Available", 1),
        ("Science Lab", "Lab", 30, 1, "Maintenance", 1),
    ]

    for name, facility_type, capacity, active, status, approval in facilities:
        db.execute("""
            INSERT OR IGNORE INTO facilities
                (name, facility_type, capacity, is_active, status,
                 requires_approval)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (name, facility_type, capacity, active, status, approval))

    db.commit()
    db.close()


def log_action(actor_user_id, action, entity_type, entity_id, details=""):
    db = get_db()
    db.execute("""
        INSERT INTO audit_log
            (actor_user_id, action, entity_type, entity_id, details)
        VALUES (?, ?, ?, ?, ?)
    """, (actor_user_id, action, entity_type, entity_id, details))


def get_user_by_id(user_id):
    return get_db().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()


def register_close_handler(app):
    app.teardown_appcontext(close_db)
