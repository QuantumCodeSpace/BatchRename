"""Durable write-ahead plan. Each operation has one atomic terminal transition."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .files import Source


class History:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS batches(
            id INTEGER PRIMARY KEY, time TEXT DEFAULT (datetime('now','localtime')),
            parent INTEGER, status TEXT NOT NULL, total INTEGER NOT NULL,
            plan TEXT NOT NULL, reason TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY,value TEXT);
            """)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def setting(self, name, default=None):
        with self.db() as db:
            row = db.execute(
                "SELECT value FROM settings WHERE name=?", (name,)
            ).fetchone()
            return row[0] if row else default

    def save(self, name, value):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (name, value))

    def list(self):
        with self.db() as db:
            return db.execute(
                "SELECT id,time,parent,status,total,reason FROM batches ORDER BY id DESC"
            ).fetchall()

    def pending(self):
        with self.db() as db:
            row = db.execute(
                "SELECT id FROM batches WHERE status='待恢复' LIMIT 1"
            ).fetchone()
            return row[0] if row else None

    def latest(self):
        with self.db() as db:
            return db.execute(
                "SELECT max(id) FROM batches WHERE parent IS NULL AND status='完成'"
            ).fetchone()[0]

    def get(self, num):
        with self.db() as db:
            record = db.execute("SELECT * FROM batches WHERE id=?", (num,)).fetchone()
            if not record:
                raise ValueError("批次不存在")
            return record, [
                (Source(Path(p), tuple(sig)), Path(t), Path(dst))
                for p, sig, t, dst in json.loads(record["plan"])
            ]

    def begin(self, plan, parent):
        data = json.dumps(
            [(str(f.path), f.signature, str(tmp), str(dst)) for f, tmp, dst in plan],
            ensure_ascii=False,
        )
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.pending():
                raise ValueError("存在未恢复的批次，请先恢复")
            if parent and self.latest() != parent:
                raise ValueError("请先撤销最近的批次")
            return db.execute(
                "INSERT INTO batches(parent,status,total,plan) VALUES (?,'待恢复',?,?)",
                (parent, len(plan), data),
            ).lastrowid

    def finish(self, num, status, reason="", parent=None):
        with self.db() as db:
            db.execute(
                "UPDATE batches SET status=?,reason=? WHERE id=?", (status, reason, num)
            )
            if parent and status == "完成":
                db.execute("UPDATE batches SET status='已撤销' WHERE id=?", (parent,))
