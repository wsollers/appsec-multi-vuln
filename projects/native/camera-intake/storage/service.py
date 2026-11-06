from flask import Flask, Response, abort, jsonify, request

import catalog

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
DB = "/media/catalog/media.db"
catalog.initialize(DB)


@app.before_request
def require_subject():
    if request.headers.get("X-Subject") not in {"alice", "bob"}:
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
