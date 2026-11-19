import os

from flask import Flask, Response, abort, jsonify, request

import catalog

PHOTO_SUBJECTS = {"alice", "bob"}
GAME_SUBJECTS = {"alice", "bob", "anonymous"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
DB = os.environ.get("CAMERA_CATALOG_DB", "/media/catalog/media.db")
if DB == ":memory:" or os.path.isdir(os.path.dirname(DB) or "."):
    catalog.initialize(DB)


def _authenticated_subject():
    subj = request.headers.get("X-Subject")
    if subj not in PHOTO_SUBJECTS:
        abort(403)
    return subj


def _json_body():
    payload = request.get_json(silent=True)
    if payload is None:
        raise ValueError("expected json request body")
    return payload


@app.errorhandler(ValueError)
def handle_value_error(exc):
    return jsonify({"error": str(exc)}), 400


@app.before_request
def require_subject():
    subj = request.headers.get("X-Subject")
    if request.path == "/photos" or request.path.startswith("/photos/"):
        if subj not in PHOTO_SUBJECTS:
            abort(403)
    elif subj not in GAME_SUBJECTS:
        abort(403)


@app.route("/photos", methods=["GET", "POST"])
def collection():
    owner = request.headers["X-Subject"]
    if request.method == "POST":
        return jsonify(catalog.save(DB, owner, request.get_json())), 201
    return jsonify(catalog.listing(DB, owner))


@app.route("/photos/<photo>", methods=["GET", "DELETE"])
@app.get("/photos/<photo>/content")
def member(photo):
    owner = request.headers["X-Subject"]
    if request.method == "DELETE":
        if not catalog.remove(DB, owner, photo):
            abort(404)
        return "", 204
    content = request.path.endswith("/content")
    value = catalog.lookup(DB, owner, photo, content)
    if value is None:
        abort(404)
    return Response(value, mimetype="image/jpeg") if content else jsonify(value)


@app.route("/telemetry", methods=["GET", "POST"])
def telemetry_collection():
    subject = request.headers["X-Subject"]
    if request.method == "POST":
        return jsonify(catalog.record_telemetry(DB, subject, _json_body())), 202
    raw_limit = request.args.get("limit", "100")
    try:
        limit = int(raw_limit)
    except ValueError as exc:
        raise ValueError("limit must be an integer") from exc
    return jsonify(
        catalog.list_telemetry(
            DB,
            event_type=request.args.get("event_type"),
            subject=request.args.get("subject"),
            limit=limit,
        )
    )


@app.route("/achievements", methods=["GET", "POST"])
def achievements_collection():
    if request.method == "POST":
        owner = _authenticated_subject()
        updated = catalog.upsert_achievement(DB, owner, _json_body())
        if updated is None:
            return jsonify({"error": "achievement not found"}), 404
        return jsonify(updated)
    owner = request.headers["X-Subject"]
    return jsonify(catalog.get_achievements(DB, owner))


@app.route("/motd", methods=["GET", "POST"])
def motd_entry():
    if request.method == "POST":
        owner = _authenticated_subject()
        return jsonify(catalog.update_motd(DB, owner, _json_body()))
    return jsonify(catalog.get_motd(DB))


@app.get("/title-storage/<revision>")
def title_storage_revision(revision):
    return jsonify(catalog.list_title_storage(DB, revision))


@app.route("/title-storage/<revision>/<key>", methods=["GET", "POST"])
def title_storage_item(revision, key):
    if request.method == "POST":
        owner = _authenticated_subject()
        return jsonify(catalog.put_title_storage(DB, revision, key, owner, _json_body()))
    entry = catalog.get_title_storage(DB, revision, key)
    if entry is None:
        return jsonify({"error": "title storage entry not found"}), 404
    return jsonify(entry)


@app.route("/camera/rig/<session_id>", methods=["GET", "POST"])
def camera_rig_item(session_id):
    if request.method == "POST":
        caller = request.headers["X-Subject"]
        return jsonify(catalog.upsert_camera_rig(DB, session_id, caller, _json_body()))
    rig = catalog.get_camera_rig(DB, session_id)
    if rig is None:
        return jsonify({"error": "camera rig not found"}), 404
    return jsonify(rig)


@app.route("/mods", methods=["GET", "POST"])
def mods_collection():
    if request.method == "POST":
        caller = _authenticated_subject()
        return jsonify(catalog.save_mod(DB, caller, _json_body())), 201
    return jsonify(catalog.list_mods(DB))


@app.get("/mods/<mod_id>/package")
def mod_package(mod_id):
    blob = catalog.get_mod_package(DB, mod_id)
    if blob is None:
        return jsonify({"error": "mod not found"}), 404
    return Response(blob, mimetype="application/octet-stream")

