"""Media catalog and live studio game services storage."""
import base64
import binascii
import hashlib
import json
import math
import sqlite3
import time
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

            CREATE TABLE IF NOT EXISTS telemetry_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                session_id TEXT NOT NULL,
                client_build TEXT NOT NULL,
                event_type TEXT NOT NULL,
                ts INTEGER NOT NULL,
                attributes_json TEXT NOT NULL);

            CREATE TABLE IF NOT EXISTS achievement_defs(
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                points INTEGER NOT NULL,
                target_progress INTEGER NOT NULL);

            CREATE TABLE IF NOT EXISTS player_achievements(
                owner TEXT NOT NULL,
                achievement_id TEXT NOT NULL REFERENCES achievement_defs(id),
                progress INTEGER NOT NULL,
                unlocked INTEGER NOT NULL,
                unlocked_at INTEGER,
                PRIMARY KEY(owner, achievement_id));

            CREATE TABLE IF NOT EXISTS motd(
                id INTEGER PRIMARY KEY CHECK (id = 1),
                title TEXT NOT NULL,
                body_html TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                updated_at INTEGER NOT NULL);

            CREATE TABLE IF NOT EXISTS title_storage(
                revision TEXT NOT NULL,
                key TEXT NOT NULL,
                value_json TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY(revision, key));

            CREATE TABLE IF NOT EXISTS camera_rigs(
                session_id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                fov REAL NOT NULL,
                pos_json TEXT NOT NULL,
                rot_json TEXT NOT NULL,
                preset TEXT NOT NULL,
                capture_photo_id TEXT,
                updated_at INTEGER NOT NULL);

            CREATE TABLE IF NOT EXISTS mods(
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                version TEXT NOT NULL,
                entrypoint TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                external_package_url TEXT,
                package_blob BLOB NOT NULL,
                size_bytes INTEGER NOT NULL,
                created_at INTEGER NOT NULL);
        """)
        db.executemany(
            """INSERT OR IGNORE INTO achievement_defs(
                   id, title, description, points, target_progress)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (
                    "first_frame",
                    "First Frame",
                    "Capture your first studio photo from a live camera rig.",
                    10,
                    1,
                ),
                (
                    "cartographer",
                    "Cartographer",
                    "Record five geotagged scout frames across playtest landmarks.",
                    25,
                    5,
                ),
                (
                    "mod_pioneer",
                    "Mod Pioneer",
                    "Publish a custom camera preset or gameplay mod package.",
                    50,
                    1,
                ),
            ],
        )
        db.execute(
            """INSERT OR IGNORE INTO motd(id, title, body_html, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                1,
                "Studio Playtest Live",
                "<p>Welcome to the studio playtest.</p>",
                "studio",
                1796400000,
            ),
        )
        db.executemany(
            """INSERT OR IGNORE INTO title_storage(
                   revision, key, value_json, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (
                    "v1",
                    "gameplay.json",
                    '{"round_time_sec":600,"default_fov":65.0,"max_squad_size":4,"photo_mode_enabled":true}',
                    "studio",
                    1796300000,
                ),
                (
                    "v2",
                    "gameplay.json",
                    '{"round_time_sec":720,"default_fov":70.0,"max_squad_size":6,"photo_mode_enabled":true,"weather_cycle":"dynamic"}',
                    "studio",
                    1796350000,
                ),
                (
                    "staging",
                    "upcoming_patch.json",
                    '{"unannounced_map":"titan_shipyard","internal_storage_upstream":"http://storage:8090","feature_flags":{"udp_diag_console":true}}',
                    "studio",
                    1796400000,
                ),
            ],
        )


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


def _require_nonempty_str(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_int(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{field} must be an integer")
    return int(value)


def record_telemetry(path, subject, payload):
    default_session = "default"
    default_build = "unknown"
    if isinstance(payload, dict) and "events" in payload:
        raw_events = payload["events"]
        if not isinstance(raw_events, list):
            raise ValueError("events must be a list")
        if payload.get("session_id") is not None:
            default_session = _require_nonempty_str(payload["session_id"], "session_id")
        if payload.get("client_build") is not None:
            default_build = _require_nonempty_str(payload["client_build"], "client_build")
    elif isinstance(payload, dict):
        raw_events = [payload]
    elif isinstance(payload, list):
        raw_events = payload
    else:
        raise ValueError("invalid telemetry payload")

    now = int(time.time())
    rows = []
    for item in raw_events:
        if not isinstance(item, dict):
            raise ValueError("telemetry event must be an object")
        event_type = _require_nonempty_str(item.get("event_type"), "event_type")
        session_id = (
            _require_nonempty_str(item["session_id"], "session_id")
            if item.get("session_id") is not None
            else default_session
        )
        client_build = (
            _require_nonempty_str(item["client_build"], "client_build")
            if item.get("client_build") is not None
            else default_build
        )
        ts = _require_int(item["ts"], "ts") if item.get("ts") is not None else now
        attributes = item.get("attributes") if item.get("attributes") is not None else {}
        if not isinstance(attributes, dict):
            raise ValueError("attributes must be an object")
        rows.append(
            (
                subject,
                session_id,
                client_build,
                event_type,
                ts,
                json.dumps(attributes, separators=(",", ":")),
            )
        )

    with database(path) as db:
        db.executemany(
            """INSERT INTO telemetry_events(
                   subject, session_id, client_build, event_type, ts, attributes_json)
               VALUES (?, ?, ?, ?, ?, ?)""",
            rows,
        )
    return {"accepted": len(rows), "subject": subject}


def list_telemetry(path, event_type=None, subject=None, limit=100):
    limit = _require_int(limit, "limit")
    if limit < 1 or limit > 1000:
        raise ValueError("limit must be between 1 and 1000")
    clauses = []
    params = []
    if event_type:
        clauses.append("event_type = ?")
        params.append(event_type)
    if subject:
        clauses.append("subject = ?")
        params.append(subject)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    with database(path) as db:
        rows = db.execute(
            f"""SELECT id, subject, session_id, client_build, event_type, ts, attributes_json
                FROM telemetry_events {where_sql}
                ORDER BY id DESC LIMIT ?""",
            tuple(params),
        ).fetchall()
    return {
        "events": [
            {
                "id": row["id"],
                "subject": row["subject"],
                "session_id": row["session_id"],
                "client_build": row["client_build"],
                "event_type": row["event_type"],
                "ts": row["ts"],
                "attributes": json.loads(row["attributes_json"]),
            }
            for row in rows
        ]
    }


def get_achievements(path, owner):
    with database(path) as db:
        rows = db.execute(
            """SELECT d.id, d.title, d.description, d.points, d.target_progress,
                      pa.progress, pa.unlocked, pa.unlocked_at
               FROM achievement_defs d
               LEFT JOIN player_achievements pa
                 ON pa.achievement_id = d.id AND pa.owner = ?
               ORDER BY d.rowid ASC""",
            (owner,),
        ).fetchall()
    return {
        "subject": owner,
        "achievements": [
            {
                "id": row["id"],
                "achievement_id": row["id"],
                "title": row["title"],
                "description": row["description"],
                "points": row["points"],
                "target_progress": row["target_progress"],
                "progress": 0 if row["progress"] is None else row["progress"],
                "unlocked": bool(row["unlocked"]) if row["unlocked"] is not None else False,
                "unlocked_at": row["unlocked_at"],
            }
            for row in rows
        ],
    }


def upsert_achievement(path, owner, payload):
    if not isinstance(payload, dict):
        raise ValueError("achievement payload must be an object")
    raw_id = payload.get("achievement_id") if payload.get("achievement_id") is not None else payload.get("id")
    achievement_id = _require_nonempty_str(raw_id, "achievement_id")
    with database(path) as db:
        defn = db.execute(
            """SELECT id, title, description, points, target_progress
               FROM achievement_defs WHERE id = ?""",
            (achievement_id,),
        ).fetchone()
        if defn is None:
            return None

        if "progress" in payload and payload["progress"] is not None:
            progress = _require_int(payload["progress"], "progress")
        else:
            progress = defn["target_progress"] if payload.get("unlocked") else 0

        if "unlocked" in payload and payload["unlocked"] is not None:
            if not isinstance(payload["unlocked"], (bool, int)):
                raise ValueError("unlocked must be a boolean")
            unlocked = 1 if payload["unlocked"] else 0
        else:
            unlocked = 1 if progress >= defn["target_progress"] else 0

        if "unlocked_at" in payload:
            unlocked_at = (
                None
                if payload["unlocked_at"] is None
                else _require_int(payload["unlocked_at"], "unlocked_at")
            )
        else:
            unlocked_at = int(time.time()) if unlocked else None

        db.execute(
            """INSERT INTO player_achievements(
                   owner, achievement_id, progress, unlocked, unlocked_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(owner, achievement_id) DO UPDATE SET
                   progress = excluded.progress,
                   unlocked = excluded.unlocked,
                   unlocked_at = excluded.unlocked_at""",
            (owner, achievement_id, progress, unlocked, unlocked_at),
        )
    return {
        "subject": owner,
        "id": defn["id"],
        "achievement_id": defn["id"],
        "title": defn["title"],
        "description": defn["description"],
        "points": defn["points"],
        "target_progress": defn["target_progress"],
        "progress": progress,
        "unlocked": bool(unlocked),
        "unlocked_at": unlocked_at,
    }


def get_motd(path):
    with database(path) as db:
        row = db.execute(
            "SELECT title, body_html, updated_by, updated_at FROM motd WHERE id = 1"
        ).fetchone()
    return {
        "title": row["title"],
        "body_html": row["body_html"],
        "updated_by": row["updated_by"],
        "updated_at": row["updated_at"],
    }


def update_motd(path, updated_by, payload):
    if not isinstance(payload, dict):
        raise ValueError("motd payload must be an object")
    title = _require_nonempty_str(payload.get("title"), "title")
    body_html = payload.get("body_html")
    if not isinstance(body_html, str):
        raise ValueError("body_html must be a string")
    now = int(time.time())
    with database(path) as db:
        db.execute(
            """INSERT INTO motd(id, title, body_html, updated_by, updated_at)
               VALUES (1, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   title = excluded.title,
                   body_html = excluded.body_html,
                   updated_by = excluded.updated_by,
                   updated_at = excluded.updated_at""",
            (title, body_html, updated_by, now),
        )
    return {
        "title": title,
        "body_html": body_html,
        "updated_by": updated_by,
        "updated_at": now,
    }


def list_title_storage(path, revision):
    _require_nonempty_str(revision, "revision")
    with database(path) as db:
        rows = db.execute(
            """SELECT key, updated_by, updated_at
               FROM title_storage WHERE revision = ? ORDER BY key ASC""",
            (revision,),
        ).fetchall()
    return {
        "revision": revision,
        "keys": [row["key"] for row in rows],
        "items": [
            {
                "key": row["key"],
                "updated_by": row["updated_by"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ],
    }


def get_title_storage(path, revision, key):
    with database(path) as db:
        row = db.execute(
            """SELECT revision, key, value_json, updated_by, updated_at
               FROM title_storage WHERE revision = ? AND key = ?""",
            (revision, key),
        ).fetchone()
    if row is None:
        return None
    return {
        "revision": row["revision"],
        "key": row["key"],
        "value": json.loads(row["value_json"]),
        "updated_by": row["updated_by"],
        "updated_at": row["updated_at"],
    }


def put_title_storage(path, revision, key, updated_by, payload):
    _require_nonempty_str(revision, "revision")
    _require_nonempty_str(key, "key")
    if isinstance(payload, dict) and "value" in payload:
        value = payload["value"]
    elif isinstance(payload, dict) and payload:
        value = payload
    else:
        raise ValueError("title storage payload must include value")
    value_json = json.dumps(value, separators=(",", ":"))
    now = int(time.time())
    with database(path) as db:
        db.execute(
            """INSERT INTO title_storage(revision, key, value_json, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(revision, key) DO UPDATE SET
                   value_json = excluded.value_json,
                   updated_by = excluded.updated_by,
                   updated_at = excluded.updated_at""",
            (revision, key, value_json, updated_by, now),
        )
    return {
        "revision": revision,
        "key": key,
        "value": value,
        "updated_by": updated_by,
        "updated_at": now,
    }


def get_camera_rig(path, session_id):
    with database(path) as db:
        row = db.execute(
            """SELECT session_id, owner, fov, pos_json, rot_json,
                      preset, capture_photo_id, updated_at
               FROM camera_rigs WHERE session_id = ?""",
            (session_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "session_id": row["session_id"],
        "owner": row["owner"],
        "fov": row["fov"],
        "position": json.loads(row["pos_json"]),
        "rotation": json.loads(row["rot_json"]),
        "preset": row["preset"],
        "capture_photo_id": row["capture_photo_id"],
        "updated_at": row["updated_at"],
    }


def _validate_vec_or_map(value, field):
    if isinstance(value, list):
        if len(value) != 3 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v))
            for v in value
        ):
            raise ValueError(f"{field} must be a 3-number vector")
        return [float(v) for v in value]
    if isinstance(value, dict):
        return value
    raise ValueError(f"{field} must be a vector or object")


def upsert_camera_rig(path, session_id, caller, payload):
    _require_nonempty_str(session_id, "session_id")
    if not isinstance(payload, dict):
        raise ValueError("camera rig payload must be an object")

    now = int(time.time())
    with database(path) as db:
        existing = db.execute(
            """SELECT owner, fov, pos_json, rot_json, preset, capture_photo_id
               FROM camera_rigs WHERE session_id = ?""",
            (session_id,),
        ).fetchone()

        owner = existing["owner"] if existing is not None else caller

        if "fov" in payload and payload["fov"] is not None:
            raw_fov = payload["fov"]
            if isinstance(raw_fov, bool) or not isinstance(raw_fov, (int, float)):
                raise ValueError("fov must be numeric")
            fov = float(raw_fov)
            if not math.isfinite(fov) or fov <= 0.0 or fov >= 180.0:
                raise ValueError("fov must be between 0 and 180")
        else:
            fov = existing["fov"] if existing is not None else 65.0

        if "position" in payload and payload["position"] is not None:
            position = _validate_vec_or_map(payload["position"], "position")
        else:
            position = json.loads(existing["pos_json"]) if existing is not None else [0.0, 0.0, 0.0]

        if "rotation" in payload and payload["rotation"] is not None:
            rotation = _validate_vec_or_map(payload["rotation"], "rotation")
        else:
            rotation = json.loads(existing["rot_json"]) if existing is not None else [0.0, 0.0, 0.0]

        if "preset" in payload and payload["preset"] is not None:
            preset = _require_nonempty_str(payload["preset"], "preset")
        else:
            preset = existing["preset"] if existing is not None else "standard"

        if "capture_photo_id" in payload:
            cap_id = payload["capture_photo_id"]
            if cap_id is not None and not isinstance(cap_id, str):
                raise ValueError("capture_photo_id must be a string or null")
        else:
            cap_id = existing["capture_photo_id"] if existing is not None else None

        pos_json = json.dumps(position, separators=(",", ":"))
        rot_json = json.dumps(rotation, separators=(",", ":"))

        db.execute(
            """INSERT INTO camera_rigs(
                   session_id, owner, fov, pos_json, rot_json,
                   preset, capture_photo_id, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id) DO UPDATE SET
                   fov = excluded.fov,
                   pos_json = excluded.pos_json,
                   rot_json = excluded.rot_json,
                   preset = excluded.preset,
                   capture_photo_id = excluded.capture_photo_id,
                   updated_at = excluded.updated_at""",
            (session_id, owner, fov, pos_json, rot_json, preset, cap_id, now),
        )

    return {
        "session_id": session_id,
        "owner": owner,
        "fov": fov,
        "position": position,
        "rotation": rotation,
        "preset": preset,
        "capture_photo_id": cap_id,
        "updated_at": now,
    }


def list_mods(path):
    with database(path) as db:
        rows = db.execute(
            """SELECT id, title, author, version, entrypoint, content_sha256,
                      external_package_url, size_bytes, created_at
               FROM mods ORDER BY id ASC"""
        ).fetchall()
    return {"mods": [dict(row) for row in rows]}


def save_mod(path, caller, payload):
    if not isinstance(payload, dict):
        raise ValueError("mod payload must be an object")
    mod_id = _require_nonempty_str(payload.get("id"), "id")
    title = _require_nonempty_str(payload.get("title"), "title")
    author = (
        _require_nonempty_str(payload["author"], "author")
        if payload.get("author")
        else caller
    )
    version = _require_nonempty_str(payload.get("version"), "version")
    entrypoint = _require_nonempty_str(payload.get("entrypoint"), "entrypoint")
    pkg_b64 = _require_nonempty_str(payload.get("package_base64"), "package_base64")
    try:
        package_blob = base64.b64decode(pkg_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("package_base64 must be valid base64") from exc

    if payload.get("content_sha256"):
        content_sha256 = _require_nonempty_str(payload["content_sha256"], "content_sha256")
    else:
        content_sha256 = hashlib.sha256(package_blob).hexdigest()

    raw_ext_url = payload.get("external_package_url")
    if raw_ext_url is not None and not isinstance(raw_ext_url, str):
        raise ValueError("external_package_url must be a string or null")
    external_url = raw_ext_url.strip() if isinstance(raw_ext_url, str) and raw_ext_url.strip() else None

    size_bytes = len(package_blob)
    created_at = int(time.time())
    with database(path) as db:
        db.execute(
            """INSERT OR REPLACE INTO mods(
                   id, title, author, version, entrypoint, content_sha256,
                   external_package_url, package_blob, size_bytes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                mod_id,
                title,
                author,
                version,
                entrypoint,
                content_sha256,
                external_url,
                package_blob,
                size_bytes,
                created_at,
            ),
        )
    return {
        "id": mod_id,
        "title": title,
        "author": author,
        "version": version,
        "entrypoint": entrypoint,
        "content_sha256": content_sha256,
        "external_package_url": external_url,
        "size_bytes": size_bytes,
        "created_at": created_at,
    }


def get_mod_package(path, mod_id):
    with database(path) as db:
        row = db.execute(
            "SELECT package_blob FROM mods WHERE id = ?",
            (mod_id,),
        ).fetchone()
    return bytes(row["package_blob"]) if row is not None else None

