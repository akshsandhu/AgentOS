from contextlib import contextmanager
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from .pdf_tools import extract_pdf_text


def now():
    return datetime.now(timezone.utc).isoformat()

class Store:

    def __init__(self, directory):

        self.root = Path(directory).resolve()

        self.root.mkdir(parents=True, exist_ok=True)

        self.uploads = self.root / "uploads"
        self.uploads.mkdir(exist_ok=True)

        with self.connect() as db:

            db.executescript("""
                CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    bytes INTEGER NOT NULL,
                    created TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    file_ids TEXT NOT NULL,
                    status TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    created TEXT NOT NULL,
                    events TEXT NOT NULL,
                    result TEXT,
                    error TEXT
                );
            """)

    @contextmanager
    def connect(self):

        db = sqlite3.connect(
            self.root / "agentos.sqlite",
            timeout=15
        )

        db.row_factory = sqlite3.Row

        try:
            with db:
                yield db

        finally:
            db.close()

    def add_file(self, name, raw):
        fid = str(uuid4())
        name = Path(name.replace("\\", "/")).name
        (self.uploads / fid).write_bytes(raw)
        with self.connect() as db:
            db.execute("INSERT INTO files VALUES (?,?,?,?)",(fid,name,len(raw),now()))
        return self.get_file(fid)

    def get_file(self, fid):
        with self.connect() as db:
            row = db.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        return dict(row) if row else None

    def list_files(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM files ORDER BY created DESC")]


    def read_file(self, fid):
        item = self.get_file(fid)
        if item is None:
            raise KeyError(fid)

        raw = (self.uploads / fid).read_bytes()

        if item["name"].lower().endswith(".pdf"):
            return item, extract_pdf_text(raw)

        return item, raw.decode("utf-8-sig")

    def create_job(self, question, file_ids, mode, engine):
        jid = str(uuid4())
        with self.connect() as db:
            db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
                (jid,question,json.dumps(file_ids),"queued",mode,engine,now(),"[]",None,None))
        return self.get_job(jid)

    def get_job(self, jid):
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if row is None:
            return None
        out = dict(row)
        for key in ("file_ids", "events", "result"):
            out[key] = json.loads(out[key]) if out[key] is not None else None
        return out

    def recent_jobs(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT id, question, status, mode, engine, created FROM jobs ORDER BY created DESC LIMIT 50")]

    def event(self, jid, agent, status, detail):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT events FROM jobs WHERE id=?", (jid,)).fetchone()
            events = json.loads(row["events"])
            events.append({"agent":agent,"status":status,"detail":detail,"at":now()})
            db.execute("UPDATE jobs SET events=? WHERE id=?", (json.dumps(events),jid))

    def set_status(self, jid, status, result=None, error=None):
        with self.connect() as db:
            db.execute("UPDATE jobs SET status=?, result=?, error=? WHERE id=?",
                (status,json.dumps(result,allow_nan=False) if result is not None else None,error,jid))

    def recover(self):
        with self.connect() as db:
            db.execute("UPDATE jobs SET status='failed',error='Interrupted by server restart.' WHERE status IN ('queued','running')")
