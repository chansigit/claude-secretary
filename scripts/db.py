"""
SQLite database layer for local email caching and search.
Stores email metadata + body locally so simple queries don't hit the API.
"""

import os
import sqlite3
import json

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "secretary.db")


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS emails (
            id TEXT PRIMARY KEY,
            subject TEXT,
            from_name TEXT,
            from_email TEXT,
            to_addresses TEXT,       -- JSON array
            cc_addresses TEXT,       -- JSON array
            received_at TEXT,        -- ISO 8601
            is_read INTEGER DEFAULT 0,
            importance TEXT DEFAULT 'normal',
            has_attachments INTEGER DEFAULT 0,
            body_preview TEXT,
            body_text TEXT,          -- full body (plain text extracted)
            body_html TEXT,          -- full body (raw HTML)
            folder TEXT DEFAULT 'inbox',
            attachments_meta TEXT,   -- JSON array of {name, type, size}
            synced_at TEXT,          -- when this row was last updated
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_emails_received ON emails(received_at DESC);
        CREATE INDEX IF NOT EXISTS idx_emails_from ON emails(from_email);
        CREATE INDEX IF NOT EXISTS idx_emails_folder ON emails(folder);
        CREATE INDEX IF NOT EXISTS idx_emails_unread ON emails(is_read, received_at DESC);

        -- FTS5 full-text search on subject + body
        -- trigram tokenizer: supports CJK and substring matching
        CREATE VIRTUAL TABLE IF NOT EXISTS emails_fts USING fts5(
            id UNINDEXED,
            subject,
            from_name,
            from_email,
            body_text,
            content=emails,
            content_rowid=rowid,
            tokenize='trigram'
        );

        -- Triggers to keep FTS in sync
        CREATE TRIGGER IF NOT EXISTS emails_ai AFTER INSERT ON emails BEGIN
            INSERT INTO emails_fts(rowid, id, subject, from_name, from_email, body_text)
            VALUES (new.rowid, new.id, new.subject, new.from_name, new.from_email, new.body_text);
        END;

        CREATE TRIGGER IF NOT EXISTS emails_ad AFTER DELETE ON emails BEGIN
            INSERT INTO emails_fts(emails_fts, rowid, id, subject, from_name, from_email, body_text)
            VALUES ('delete', old.rowid, old.id, old.subject, old.from_name, old.from_email, old.body_text);
        END;

        CREATE TRIGGER IF NOT EXISTS emails_au AFTER UPDATE ON emails BEGIN
            INSERT INTO emails_fts(emails_fts, rowid, id, subject, from_name, from_email, body_text)
            VALUES ('delete', old.rowid, old.id, old.subject, old.from_name, old.from_email, old.body_text);
            INSERT INTO emails_fts(rowid, id, subject, from_name, from_email, body_text)
            VALUES (new.rowid, new.id, new.subject, new.from_name, new.from_email, new.body_text);
        END;

        -- Sync state tracking
        CREATE TABLE IF NOT EXISTS sync_state (
            key TEXT PRIMARY KEY,
            value TEXT
        );
    """)
    conn.commit()
    conn.close()


def upsert_email(conn, email):
    """Insert or update a single email record."""
    conn.execute("""
        INSERT INTO emails (id, subject, from_name, from_email, to_addresses, cc_addresses,
                           received_at, is_read, importance, has_attachments, body_preview,
                           body_text, body_html, folder, attachments_meta, synced_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
        ON CONFLICT(id) DO UPDATE SET
            subject=excluded.subject,
            from_name=excluded.from_name,
            from_email=excluded.from_email,
            to_addresses=excluded.to_addresses,
            cc_addresses=excluded.cc_addresses,
            received_at=excluded.received_at,
            is_read=excluded.is_read,
            importance=excluded.importance,
            has_attachments=excluded.has_attachments,
            body_preview=excluded.body_preview,
            body_text=COALESCE(excluded.body_text, emails.body_text),
            body_html=COALESCE(excluded.body_html, emails.body_html),
            folder=excluded.folder,
            attachments_meta=COALESCE(excluded.attachments_meta, emails.attachments_meta),
            synced_at=datetime('now')
    """, (
        email.get("id"),
        email.get("subject", ""),
        email.get("from_name", ""),
        email.get("from_email", ""),
        json.dumps(email.get("to", [])),
        json.dumps(email.get("cc", [])),
        email.get("received_at", email.get("date", "")),
        0 if email.get("unread", True) else 1,
        email.get("importance", "normal"),
        1 if email.get("has_attachments", False) else 0,
        email.get("preview", email.get("body_preview", "")),
        email.get("body_text"),
        email.get("body_html"),
        email.get("folder", "inbox"),
        json.dumps(email.get("attachments", [])) if email.get("attachments") else None,
    ))


def get_sync_state(conn, key):
    row = conn.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_sync_state(conn, key, value):
    conn.execute(
        "INSERT INTO sync_state(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value)
    )


def search_emails(conn, query=None, from_email=None, date_from=None, date_to=None,
                   unread_only=False, folder=None, importance=None, limit=50, offset=0):
    """
    Search emails locally. For simple filters (date, sender, folder) uses SQL.
    For keyword search, uses FTS5 full-text index.
    """
    # trigram tokenizer needs 3+ chars; short queries use SQL LIKE fallback
    use_fts = query and len(query) >= 3

    if use_fts and not any([from_email, date_from, date_to, unread_only, folder, importance]):
        # Pure full-text search
        rows = conn.execute("""
            SELECT e.* FROM emails e
            JOIN emails_fts fts ON e.rowid = fts.rowid
            WHERE emails_fts MATCH ?
            ORDER BY e.received_at DESC
            LIMIT ? OFFSET ?
        """, (query, limit, offset)).fetchall()
        return [_deserialize_row(r) for r in rows]

    # Build filtered SQL query
    conditions = []
    params = []

    if query and use_fts:
        conditions.append("e.rowid IN (SELECT rowid FROM emails_fts WHERE emails_fts MATCH ?)")
        params.append(query)
    elif query:
        # Short query fallback: LIKE on subject + body + from
        like_pat = f"%{query}%"
        conditions.append("(e.subject LIKE ? OR e.body_text LIKE ? OR e.from_name LIKE ? OR e.from_email LIKE ?)")
        params.extend([like_pat, like_pat, like_pat, like_pat])
    if from_email:
        conditions.append("e.from_email LIKE ?")
        params.append(f"%{from_email}%")
    if date_from:
        conditions.append("e.received_at >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("e.received_at <= ?")
        params.append(date_to)
    if unread_only:
        conditions.append("e.is_read = 0")
    if folder:
        conditions.append("e.folder = ?")
        params.append(folder)
    if importance:
        conditions.append("e.importance = ?")
        params.append(importance)

    where = " AND ".join(conditions) if conditions else "1=1"
    params.extend([limit, offset])

    rows = conn.execute(f"""
        SELECT e.* FROM emails e
        WHERE {where}
        ORDER BY e.received_at DESC
        LIMIT ? OFFSET ?
    """, params).fetchall()
    return [_deserialize_row(r) for r in rows]


def _deserialize_row(row):
    """Convert a DB row to dict, deserializing JSON fields and normalizing names."""
    d = dict(row)
    # Normalize is_read (int 0/1) → read (bool)
    if "is_read" in d:
        d["read"] = bool(d["is_read"])
    for field in ("to_addresses", "cc_addresses", "attachments_meta"):
        if field in d and isinstance(d[field], str):
            try:
                d[field] = json.loads(d[field])
            except (json.JSONDecodeError, TypeError):
                pass
    return d


def get_email_by_id(conn, email_id):
    row = conn.execute("SELECT * FROM emails WHERE id=?", (email_id,)).fetchone()
    return _deserialize_row(row) if row else None


def get_db_stats(conn):
    total = conn.execute("SELECT COUNT(*) as c FROM emails").fetchone()["c"]
    unread = conn.execute("SELECT COUNT(*) as c FROM emails WHERE is_read=0").fetchone()["c"]
    oldest = conn.execute("SELECT MIN(received_at) as d FROM emails").fetchone()["d"]
    newest = conn.execute("SELECT MAX(received_at) as d FROM emails").fetchone()["d"]
    sync_rows = conn.execute("SELECT key, value FROM sync_state WHERE key LIKE 'last_sync_%'").fetchall()
    last_syncs = {row["key"]: row["value"] for row in sync_rows}
    return {
        "total_emails": total,
        "unread_emails": unread,
        "oldest_email": oldest,
        "newest_email": newest,
        "last_syncs": last_syncs,
    }


# Initialize DB on import
init_db()
