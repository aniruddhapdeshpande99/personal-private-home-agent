"""Requests worth learning from (unsure, handed off, corrected), kept on the PC for retraining Laya."""
import sqlite3
import time

KINDS = ("unsure", "handoff", "corrected")


class Log:
    def __init__(self, path, max_days=30, max_bytes=5_000_000, clock=time.time):
        self.path, self.max_age, self.max_bytes, self.clock = path, max_days * 86400, max_bytes, clock
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at REAL, text TEXT, intent TEXT,"
                       " confidence REAL, kind TEXT, note TEXT)")

    def _db(self):
        return sqlite3.connect(self.path)

    def record(self, text, intent, confidence, kind, note=""):
        if kind not in KINDS:
            return
        with self._db() as db:
            db.execute("INSERT INTO log (at, text, intent, confidence, kind, note) VALUES (?,?,?,?,?,?)",
                       (self.clock(), text, intent, confidence, kind, note))

    def prune(self):
        db = self._db()
        with db:
            db.execute("DELETE FROM log WHERE at < ?", (self.clock() - self.max_age,))
        while True:
            db.execute("VACUUM")
            if self.path.stat().st_size <= self.max_bytes:
                break
            n = db.execute("SELECT COUNT(*) FROM log").fetchone()[0]
            if not n:
                break
            with db:  # drop the oldest tenth and measure again
                db.execute("DELETE FROM log WHERE id IN (SELECT id FROM log ORDER BY id LIMIT ?)", (max(1, n // 10),))
        db.close()

    def count(self):
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM log").fetchone()[0]

    def export(self):
        with self._db() as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute("SELECT at, text, intent, confidence, kind, note FROM log ORDER BY id")]
