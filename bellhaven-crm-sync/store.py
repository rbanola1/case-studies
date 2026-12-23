"""The decision log: a small SQLite file that remembers every suggestion and every answer."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import config

TABLE = """CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY, body TEXT NOT NULL, status TEXT NOT NULL,
    created_account TEXT, result TEXT, updated_at TEXT NOT NULL)"""


def _run(sql, args=()):
    with closing(sqlite3.connect(config.DB_PATH, timeout=10)) as db, db:
        db.execute(TABLE)
        cursor = db.execute(sql, args)
        return cursor.fetchall(), cursor.rowcount


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_new(fixes):
    """Add new suggestions, skip decided ones, and drop pending ones that no longer apply."""
    known = {row["id"]: row["status"] for row in everything()}
    ids = {f["id"] for f in fixes}
    for old_id, status in known.items():
        if status == "pending" and old_id not in ids:
            _run("DELETE FROM proposals WHERE id = ? AND status = 'pending'", (old_id,))
    new = [f for f in fixes if f["id"] not in known]
    for fix in new:
        _run("INSERT OR IGNORE INTO proposals VALUES (?, ?, 'pending', NULL, '', ?)", (fix["id"], json.dumps(fix), now()))
    skipped = sum(1 for f in fixes if known.get(f["id"], "pending") != "pending")
    return len(new), skipped


def everything():
    rows, _ = _run("SELECT id, body, status, created_account, result, updated_at FROM proposals ORDER BY rowid")
    return [{**json.loads(r[1]), "status": r[2], "created_account": r[3], "result": r[4], "updated_at": r[5]} for r in rows]


def get(proposal_id):
    return next((p for p in everything() if p["id"] == proposal_id), None)


def move(proposal_id, old, new, result=""):
    """Change status only if it is still `old`, so a double click cannot write twice."""
    _, changed = _run("UPDATE proposals SET status = ?, result = ?, updated_at = ? WHERE id = ? AND status = ?",
                      (new, result, now(), proposal_id, old))
    return changed == 1


def remember_created(proposal_id, account_id):
    _run("UPDATE proposals SET created_account = ? WHERE id = ?", (account_id, proposal_id))
