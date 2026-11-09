"""Loopback development issuer: one client, two test accounts, no federation."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask, abort, jsonify, redirect, render_template_string, request
from urllib.parse import urlencode

ORIGIN = "http://127.0.0.1:8784"
ISS = ORIGIN + "/oidc"
CLIENT = "camera-web"
CALLBACK = ORIGIN + "/callback"
SCOPE = "openid photos"
USERS = ("alice", "bob")
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8192
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
codes, tokens = {}, {}
os.umask(0o077)
credentials = {sub: secrets.token_urlsafe(24) for sub in USERS}
for sub, password in credentials.items():
    Path("/run/identity", sub).write_text(password)


@app.get("/oidc/.well-known/openid-configuration")
def discovery():
    return jsonify(issuer=ISS, authorization_endpoint=ISS + "/authorize",
                   token_endpoint=ISS + "/token", jwks_uri=ISS + "/keys",
                   response_types_supported=["code"], subject_types_supported=["public"],
                   id_token_signing_alg_values_supported=["RS256"],
                   grant_types_supported=["authorization_code"],
                   token_endpoint_auth_methods_supported=["none"],
                   scopes_supported=["openid", "photos"], code_challenge_methods_supported=["S256"])


@app.get("/oidc/keys")
def keys():
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return jsonify(keys=[dict(jwk, kid="local", use="sig", alg="RS256")])


def prune(store):
    now = time.time()
    for k in [k for k, v in store.items() if v["exp"] <= now]:
        del store[k]


@app.route("/oidc/authorize", methods=["GET", "POST"])
def authorize():
    form = request.args if request.method == "GET" else request.form
    expected = {"client_id": CLIENT, "redirect_uri": CALLBACK, "scope": SCOPE,
                "response_type": "code", "code_challenge_method": "S256"}
    if any(form.get(k) != v for k, v in expected.items()):
        abort(400)
    if not all(re.fullmatch(r"[a-zA-Z0-9_-]{20,128}", form.get(k, "")) for k in ("nonce", "state")):
        abort(400)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", form.get("code_challenge", "")):
        abort(400)
    if request.method == "GET":
        fields = {k: form[k] for k in (*expected, "nonce", "state", "code_challenge")}
        return render_template_string("""<!doctype html><title>Camera sign-in</title>
        <form action="/oidc/authorize" method="post"><h1>Local camera account</h1>
        {% for k,v in fields.items() %}<input type="hidden" name="{{ k }}" value="{{ v }}">{% endfor %}
        <label>Account <select name="user"><option>alice</option><option>bob</option></select></label>
        <label>Password <input type="password" name="password" required></label>
        <button>Sign in</button></form>""", fields=fields)
    sub = form.get("user")
    if request.headers.get("Origin") != ORIGIN or sub not in USERS or not hmac.compare_digest(
            credentials[sub].encode(), form.get("password", "").encode()):
        abort(403)
    prune(codes)
    if len(codes) >= 128:
        abort(429)
    code = secrets.token_urlsafe(32)
    codes[code] = {"sub": sub, "nonce": form["nonce"], "challenge": form["code_challenge"],
                   "exp": time.time() + 60}
    return redirect(CALLBACK + "?" + urlencode({"code": code, "state": form["state"]}), code=303)


@app.post("/oidc/token")
def exchange():
    f = request.form
    if (f.get("grant_type"), f.get("client_id"), f.get("redirect_uri")) != (
            "authorization_code", CLIENT, CALLBACK):
        return jsonify(error="invalid_request"), 400
    verifier = f.get("code_verifier", "")
    if not re.fullmatch(r"[a-zA-Z0-9._~-]{43,128}", verifier):
        return jsonify(error="invalid_grant"), 400
    prune(codes)
    row = codes.get(f.get("code"))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    if not row or not hmac.compare_digest(row["challenge"], challenge):
        return jsonify(error="invalid_grant"), 400
    prune(tokens)
    if len(tokens) >= 256:
        abort(429)
    del codes[f["code"]]
    now = int(time.time())
    access = secrets.token_urlsafe(32)
    tokens[access] = {"iss": ISS, "aud": "camera-api", "sub": row["sub"], "scope": "photos",
                      "token_type": "Bearer", "exp": now + 600}
    signed = jwt.encode({"iss": ISS, "aud": CLIENT, "sub": row["sub"], "nonce": row["nonce"],
                         "iat": now, "exp": now + 600}, key, algorithm="RS256", headers={"kid": "local"})
    return jsonify(token_type="Bearer", expires_in=600, scope=SCOPE, access_token=access, id_token=signed)


@app.post("/internal/introspect")
def introspect():
    if request.remote_addr != "127.0.0.1":
        abort(403)
    prune(tokens)
    row = tokens.get(request.form.get("token"))
    return jsonify(active=True, **row) if row else jsonify(active=False)
