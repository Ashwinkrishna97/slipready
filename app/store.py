"""SQLite store: remembers every email already handled, so nothing is done twice (even after a restart)."""
import sqlite3
from . import config


def connect():
    config.DATA.mkdir(exist_ok=True)
    db = sqlite3.connect(config.DATA / "assistant.db")
    db.execute("""CREATE TABLE IF NOT EXISTS seen (
        message_id TEXT PRIMARY KEY, outcome TEXT NOT NULL, case_no INTEGER, reply_sent INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS cases (
        case_no INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT UNIQUE NOT NULL,
        subject TEXT, files TEXT, folder TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ai_usage (day TEXT PRIMARY KEY, requests INTEGER DEFAULT 0, tokens INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_ai (
        case_no INTEGER PRIMARY KEY, status TEXT NOT NULL, result TEXT, next_try REAL DEFAULT 0,
        first_try REAL, attempts INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_ai2 (
        case_no INTEGER, rev INTEGER DEFAULT 0, status TEXT NOT NULL, result TEXT, next_try REAL DEFAULT 0,
        first_try REAL, attempts INTEGER DEFAULT 0, PRIMARY KEY(case_no, rev))""")
    db.execute("""CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_state (
        case_no INTEGER PRIMARY KEY, customer_email TEXT, customer_source TEXT, address_note TEXT, orig_subject TEXT,
        state TEXT DEFAULT 'new', draft_text TEXT, draft_version INTEGER DEFAULT 0, draft_msg_id TEXT, draft_thread_id TEXT,
        sent_msg_id TEXT, sent_thread_id TEXT, sent_version INTEGER DEFAULT 0, last_status TEXT, updates INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS updates (
        message_id TEXT PRIMARY KEY, case_no INTEGER, k INTEGER, done INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS revisions (
        message_id TEXT PRIMARY KEY, case_no INTEGER, instruction TEXT, done INTEGER DEFAULT 0)""")
    for col in ("broker_root_msg_id TEXT", "broker_thread_id TEXT"):
        try:
            db.execute(f"ALTER TABLE case_state ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass  # already there
    db.execute("""CREATE TABLE IF NOT EXISTS case_msgs (case_no INTEGER, msg_id TEXT, PRIMARY KEY(case_no, msg_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS approvable (case_no INTEGER, msg_id TEXT, version INTEGER, PRIMARY KEY(case_no, msg_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS decisions (case_no INTEGER, item_id TEXT, k INTEGER, choice TEXT, PRIMARY KEY(case_no, item_id, k))""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_history (
        case_no INTEGER, k INTEGER, item_id TEXT, label TEXT, old_text TEXT, new_text TEXT, status TEXT, reason TEXT,
        PRIMARY KEY(case_no, k, item_id))""")
    db.commit()
    return db
