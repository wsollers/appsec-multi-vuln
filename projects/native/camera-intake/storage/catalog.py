"""Media catalog. All writes for a request share a transaction."""
import base64
import sqlite3
import uuid
from contextlib import contextmanager


@contextmanager
def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    with database(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS photos(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, lat REAL, lon REAL,
                original BLOB NOT NULL);
            CREATE INDEX IF NOT EXISTS by_owner ON photos(owner, id);
            CREATE TABLE IF NOT EXISTS downloads(
                photo TEXT PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
                jpeg BLOB NOT NULL);
        """)


def metadata(row):
    return {"id": row["id"], "owner": row["owner"],
            "gps": None if row["lat"] is None else [row["lat"], row["lon"]]}


def save(path, owner, photos):
    result = []
    with database(path) as db:
        for item in photos:
            photo = uuid.uuid4().hex
            lat, lon = item["gps"] or (None, None)
            db.execute("INSERT INTO photos VALUES(?,?,?,?,?)",
                       (photo, owner, lat, lon, base64.b64decode(item["original"], validate=True)))
            db.execute("INSERT INTO downloads VALUES(?,?)",
                       (photo, base64.b64decode(item["download"], validate=True)))
            result.append({"id": photo, "owner": owner, "gps": item["gps"]})
    return result


def listing(path, owner):
    with database(path) as db:
        return [metadata(row) for row in db.execute(
            "SELECT id,owner,lat,lon FROM photos WHERE owner=? ORDER BY id", (owner,))]


def lookup(path, owner, photo, content=False):
    with database(path) as db:
        if content:
            row = db.execute("""SELECT jpeg FROM downloads JOIN photos ON photo=id
                                WHERE owner=? AND id=?""", (owner, photo)).fetchone()
            return row["jpeg"] if row else None
        row = db.execute("SELECT id,owner,lat,lon FROM photos WHERE owner=? AND id=?",
                         (owner, photo)).fetchone()
        return metadata(row) if row else None


def remove(path, owner, photo):
    with database(path) as db:
        return db.execute("DELETE FROM photos WHERE owner=? AND id=?", (owner, photo)).rowcount == 1
