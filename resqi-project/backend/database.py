import os
import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = str(Path(__file__).resolve().parent / "resq.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cursor = conn.cursor()

    # --- Users ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # --- Sessions (simple token-based auth) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # --- Emergency contacts ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS emergency_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            contact_name TEXT NOT NULL,
            contact_email TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # --- Push notification subscriptions (web push) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS push_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            subscription_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # --- Per-user latest known location ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_locations (
            user_id INTEGER PRIMARY KEY,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # --- Risk snapshots (now per-user) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            collected_at TEXT NOT NULL,
            risk_level TEXT,
            risk_score INTEGER,
            raw_data TEXT
        )
    """)

    # --- Safety check-in responses ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS safety_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            responded_at TEXT NOT NULL,
            status TEXT NOT NULL,
            risk_level TEXT,
            latitude REAL,
            longitude REAL
        )
    """)

    # --- Pending check-ins awaiting a response (drives the escalation timer) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pending_checkins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            triggered_at TEXT NOT NULL,
            risk_level TEXT,
            reason TEXT,
            resolved INTEGER DEFAULT 0,
            escalated INTEGER DEFAULT 0
        )
    """)

    # --- SOS log ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sos_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            triggered_at TEXT NOT NULL,
            trigger_type TEXT,
            latitude REAL,
            longitude REAL,
            notified_contacts TEXT
        )
    """)

    conn.commit()
    conn.close()


# ---------------- Users ----------------

def create_user(name, email, password_hash):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO users (name, email, password_hash, created_at)
        VALUES (?, ?, ?, ?)
    """, (name, email, password_hash, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    user_id = cursor.lastrowid
    conn.close()
    return user_id


def get_user_by_email(email):
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ---------------- Sessions ----------------

def create_session(token, user_id):
    conn = get_conn()
    conn.execute("""
        INSERT INTO sessions (token, user_id, created_at)
        VALUES (?, ?, ?)
    """, (token, user_id, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()


def get_session_user(token):
    conn = get_conn()
    row = conn.execute("""
        SELECT users.* FROM sessions
        JOIN users ON sessions.user_id = users.id
        WHERE sessions.token = ?
    """, (token,)).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_session(token):
    conn = get_conn()
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()
    conn.close()


# ---------------- Emergency contacts ----------------

def add_emergency_contact(user_id, contact_name, contact_email):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO emergency_contacts (user_id, contact_name, contact_email, created_at)
        VALUES (?, ?, ?, ?)
    """, (user_id, contact_name, contact_email, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    contact_id = cursor.lastrowid
    conn.close()
    return contact_id


def get_emergency_contacts(user_id):
    conn = get_conn()
    rows = conn.execute("""
        SELECT * FROM emergency_contacts WHERE user_id = ? ORDER BY id
    """, (user_id,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def delete_emergency_contact(contact_id, user_id):
    conn = get_conn()
    conn.execute("""
        DELETE FROM emergency_contacts WHERE id = ? AND user_id = ?
    """, (contact_id, user_id))
    conn.commit()
    conn.close()


# ---------------- Push subscriptions ----------------

def save_push_subscription(user_id, subscription_dict):
    conn = get_conn()
    cursor = conn.cursor()
    existing = conn.execute("""
        SELECT id FROM push_subscriptions WHERE user_id = ? AND subscription_json = ?
    """, (user_id, json.dumps(subscription_dict))).fetchone()
    if existing:
        conn.close()
        return existing["id"]

    cursor.execute("""
        INSERT INTO push_subscriptions (user_id, subscription_json, created_at)
        VALUES (?, ?, ?)
    """, (user_id, json.dumps(subscription_dict), datetime.now(timezone.utc).isoformat()))
    conn.commit()
    sub_id = cursor.lastrowid
    conn.close()
    return sub_id


def get_push_subscriptions(user_id):
    conn = get_conn()
    rows = conn.execute("""
        SELECT * FROM push_subscriptions WHERE user_id = ?
    """, (user_id,)).fetchall()
    conn.close()
    return [json.loads(row["subscription_json"]) for row in rows]


def get_all_users_with_subscriptions():
    conn = get_conn()
    rows = conn.execute("""
        SELECT DISTINCT users.id, users.name, users.email,
               user_locations.latitude, user_locations.longitude
        FROM users
        JOIN push_subscriptions ON push_subscriptions.user_id = users.id
        LEFT JOIN user_locations ON user_locations.user_id = users.id
    """).fetchall()
    conn.close()
    return [dict(row) for row in rows]


# ---------------- User location ----------------

def update_user_location(user_id, latitude, longitude):
    conn = get_conn()
    conn.execute("""
        INSERT INTO user_locations (user_id, latitude, longitude, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            latitude = excluded.latitude,
            longitude = excluded.longitude,
            updated_at = excluded.updated_at
    """, (user_id, latitude, longitude, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()


def get_user_location(user_id):
    conn = get_conn()
    row = conn.execute("""
        SELECT * FROM user_locations WHERE user_id = ?
    """, (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ---------------- Snapshots ----------------

def save_snapshot(environment_data, risk_assessment, user_id=None):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO snapshots (user_id, collected_at, risk_level, risk_score, raw_data)
        VALUES (?, ?, ?, ?, ?)
    """, (
        user_id,
        environment_data["collected_at"],
        risk_assessment["risk_level"],
        risk_assessment["risk_score"],
        json.dumps({**environment_data, **risk_assessment})
    ))
    conn.commit()
    conn.close()


def get_history(user_id=None, limit=20):
    conn = get_conn()
    if user_id is not None:
        rows = conn.execute("""
            SELECT * FROM snapshots WHERE user_id = ? ORDER BY id DESC LIMIT ?
        """, (user_id, limit)).fetchall()
    else:
        rows = conn.execute("""
            SELECT * FROM snapshots ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


# ---------------- Safety responses ----------------

def save_safety_response(user_id, status, risk_level, latitude, longitude):
    conn = get_conn()
    conn.execute("""
        INSERT INTO safety_responses (user_id, responded_at, status, risk_level, latitude, longitude)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        user_id, datetime.now(timezone.utc).isoformat(), status, risk_level, latitude, longitude
    ))
    conn.commit()
    conn.close()


def get_safety_responses(user_id=None, limit=20):
    conn = get_conn()
    if user_id is not None:
        rows = conn.execute("""
            SELECT * FROM safety_responses WHERE user_id = ? ORDER BY id DESC LIMIT ?
        """, (user_id, limit)).fetchall()
    else:
        rows = conn.execute("""
            SELECT * FROM safety_responses ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


# ---------------- Pending check-ins (escalation timer) ----------------

def create_pending_checkin(user_id, risk_level, reason):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO pending_checkins (user_id, triggered_at, risk_level, reason, resolved, escalated)
        VALUES (?, ?, ?, ?, 0, 0)
    """, (user_id, datetime.now(timezone.utc).isoformat(), risk_level, reason))
    conn.commit()
    checkin_id = cursor.lastrowid
    conn.close()
    return checkin_id


def resolve_pending_checkins(user_id):
    conn = get_conn()
    conn.execute("""
        UPDATE pending_checkins SET resolved = 1 WHERE user_id = ? AND resolved = 0
    """, (user_id,))
    conn.commit()
    conn.close()


def get_unresolved_checkins_older_than(minutes):
    conn = get_conn()
    rows = conn.execute("""
        SELECT * FROM pending_checkins WHERE resolved = 0 AND escalated = 0
    """).fetchall()
    conn.close()
    cutoff = datetime.now(timezone.utc).timestamp() - (minutes * 60)
    result = []
    for row in rows:
        row_dict = dict(row)
        triggered_ts = datetime.fromisoformat(row_dict["triggered_at"]).timestamp()
        if triggered_ts <= cutoff:
            result.append(row_dict)
    return result


def mark_checkin_escalated(checkin_id):
    conn = get_conn()
    conn.execute("""
        UPDATE pending_checkins SET escalated = 1 WHERE id = ?
    """, (checkin_id,))
    conn.commit()
    conn.close()


def has_recent_pending_checkin(user_id, within_minutes=15):
    conn = get_conn()
    rows = conn.execute("""
        SELECT * FROM pending_checkins WHERE user_id = ? AND resolved = 0
        ORDER BY id DESC LIMIT 1
    """, (user_id,)).fetchall()
    conn.close()
    if not rows:
        return False
    last = dict(rows[0])
    triggered_ts = datetime.fromisoformat(last["triggered_at"]).timestamp()
    now_ts = datetime.now(timezone.utc).timestamp()
    return (now_ts - triggered_ts) < (within_minutes * 60)


# ---------------- SOS events ----------------

def log_sos_event(user_id, trigger_type, latitude, longitude, notified_contacts):
    conn = get_conn()
    conn.execute("""
        INSERT INTO sos_events (user_id, triggered_at, trigger_type, latitude, longitude, notified_contacts)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        user_id, datetime.now(timezone.utc).isoformat(), trigger_type,
        latitude, longitude, json.dumps(notified_contacts)
    ))
    conn.commit()
    conn.close()


def get_sos_events(user_id=None, limit=20):
    conn = get_conn()
    if user_id is not None:
        rows = conn.execute("""
            SELECT * FROM sos_events WHERE user_id = ? ORDER BY id DESC LIMIT ?
        """, (user_id, limit)).fetchall()
    else:
        rows = conn.execute("""
            SELECT * FROM sos_events ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]