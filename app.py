import hmac
import json
import logging
import os
import re
import sqlite3
import base64
import hashlib
import ipaddress
import time
import threading
from datetime import datetime, timezone
from datetime import timedelta
from functools import wraps
from urllib.parse import quote

import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, jsonify, render_template, request, session, has_request_context, send_file
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.exceptions import HTTPException

app = Flask(__name__)
app.secret_key = os.environ["SESSION_SECRET"]
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=512 * 1024 * 1024,
)
ACS_DEFAULT = os.environ["ACS_NBI_URL"].rstrip("/")
ADMIN_USER = os.getenv("ADMIN_USER", "NoiSens")
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
APP_VERSION = os.getenv("APP_VERSION", "1.35.1")
DB_PATH = os.getenv("USER_DB_PATH", "/data/users.db")
MUTATING = {"POST", "PUT", "DELETE", "PATCH"}
ROLES = {"admin", "operator", "viewer"}
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
FERNET = Fernet(base64.urlsafe_b64encode(hashlib.sha256(app.secret_key.encode()).digest()))
CRM_CACHE = {}
RIPE_CACHE = {}


def db():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with db() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','operator','viewer')),
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute(
            """INSERT OR IGNORE INTO users
               (username, display_name, password_hash, role, active)
               VALUES (?, ?, ?, 'admin', 1)""",
            (ADMIN_USER, ADMIN_USER, generate_password_hash(ADMIN_PASSWORD)),
        )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                username TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '',
                result TEXT NOT NULL DEFAULT 'success'
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS audit_log_timestamp ON audit_log(timestamp DESC)"
        )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT '',
                encrypted INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute(
            "INSERT OR IGNORE INTO settings(key, value, encrypted) VALUES ('acs_nbi_url', ?, 0)",
            (ACS_DEFAULT,),
        )
        connection.execute("""CREATE TABLE IF NOT EXISTS traffic_counters (
            device_id TEXT PRIMARY KEY, access_type TEXT NOT NULL DEFAULT '',
            received INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS traffic_samples (
            bucket INTEGER PRIMARY KEY, timestamp TEXT NOT NULL,
            received INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL DEFAULT 0,
            media_json TEXT NOT NULL DEFAULT '{}'
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS device_traffic_samples (
            device_id TEXT NOT NULL, bucket INTEGER NOT NULL, timestamp TEXT NOT NULL,
            received INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(device_id, bucket)
        )""")
        connection.execute("CREATE INDEX IF NOT EXISTS device_traffic_bucket ON device_traffic_samples(bucket)")
        connection.execute("""CREATE TABLE IF NOT EXISTS udp_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL,
            started_at INTEGER NOT NULL, ends_at INTEGER NOT NULL,
            downstream_duration INTEGER NOT NULL, upstream_duration INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'running', result TEXT NOT NULL DEFAULT '',
            refreshed INTEGER NOT NULL DEFAULT 0, created_by TEXT NOT NULL DEFAULT ''
        )""")
        connection.execute("CREATE INDEX IF NOT EXISTS udp_tests_device ON udp_tests(device_id, id DESC)")
        connection.execute("""CREATE TABLE IF NOT EXISTS diagnostic_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL,
            kind TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', root TEXT NOT NULL,
            started_at INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'running',
            result TEXT NOT NULL DEFAULT '{}', refreshed INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL DEFAULT ''
        )""")
        connection.execute("CREATE INDEX IF NOT EXISTS diagnostic_jobs_device ON diagnostic_jobs(device_id, id DESC)")


init_db()


def logged_in(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("authenticated"):
            return jsonify(error="Nicht angemeldet"), 401
        if request.method in MUTATING:
            token = request.headers.get("X-CSRF-Token", "")
            if not token or not hmac.compare_digest(token, session.get("csrf", "")):
                return jsonify(error="Ungültiger Sicherheitstoken"), 403
        return fn(*args, **kwargs)
    return wrapper


def require_roles(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if session.get("role") not in roles:
                return jsonify(error="Keine Berechtigung für diese Aktion"), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def user_json(row):
    return {
        "id": row["id"],
        "username": row["username"],
        "displayName": row["display_name"],
        "role": row["role"],
        "active": bool(row["active"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def audit(action, target="", details="", result="success"):
    try:
        with db() as connection:
            connection.execute(
                "INSERT INTO audit_log(timestamp, username, action, target, details, result) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now(timezone.utc).isoformat(),
                    session.get("user", "system"),
                    action,
                    str(target)[:500],
                    str(details)[:2000],
                    result,
                ),
            )
    except Exception:
        app.logger.exception("audit write failed")


def setting(key, default=""):
    with db() as connection:
        row = connection.execute("SELECT value, encrypted FROM settings WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    if not row["encrypted"]:
        return row["value"]
    try:
        return FERNET.decrypt(row["value"].encode()).decode()
    except InvalidToken:
        app.logger.error("could not decrypt setting key=%s", key)
        return default


def save_setting(key, value, encrypted=False):
    stored = FERNET.encrypt(str(value).encode()).decode() if encrypted else str(value)
    with db() as connection:
        connection.execute(
            """INSERT INTO settings(key, value, encrypted, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value, encrypted=excluded.encrypted,
               updated_at=CURRENT_TIMESTAMP""",
            (key, stored, int(encrypted)),
        )


def crm_request(path, *, params=None, timeout=8):
    url = setting("crm_url").rstrip("/")
    api_key = setting("crm_api_key")
    if not url or not api_key:
        raise RuntimeError("CRM ist nicht vollständig konfiguriert")
    response = requests.get(
        f"{url}/api/v1/{path.lstrip('/')}", params=params,
        headers={"X-Api-Key": api_key, "Accept": "application/json"}, timeout=timeout,
    )
    if not response.ok:
        raise RuntimeError(f"EspoCRM antwortet mit HTTP {response.status_code}")
    return response.json()


def crm_customer(customer_number):
    number = str(customer_number).strip()
    cached = CRM_CACHE.get(number)
    if cached and cached[0] > time.time():
        return cached[1]
    entity = setting("crm_entity", "Account")
    number_field = setting("crm_number_field", "cCustomerNumber")
    name_field = setting("crm_name_field", "name")
    payload = crm_request(entity, params={
        "maxSize": 2,
        "select": f"id,{name_field},{number_field}",
        "where[0][type]": "equals",
        "where[0][attribute]": number_field,
        "where[0][value]": number,
    })
    rows = payload.get("list", [])
    result = {"found": bool(rows), "name": rows[0].get(name_field) if rows else None,
              "id": rows[0].get("id") if rows else None, "customerNumber": number}
    CRM_CACHE[number] = (time.time() + 300, result)
    return result


def ripe_provider(address):
    ip = ipaddress.ip_address(str(address))
    if not ip.is_global:
        return {"public": False, "provider": None, "asn": None, "prefix": None}
    cached = RIPE_CACHE.get(str(ip))
    if cached and cached[0] > time.time():
        return cached[1]
    network_response = requests.get(
        "https://stat.ripe.net/data/network-info/data.json",
        params={"resource": str(ip)}, timeout=10,
    )
    network_response.raise_for_status()
    network = network_response.json().get("data", {})
    asns = network.get("asns") or []
    asn = asns[0] if asns else None
    provider = None
    if asn:
        as_response = requests.get(
            "https://stat.ripe.net/data/as-overview/data.json",
            params={"resource": f"AS{asn}"}, timeout=10,
        )
        as_response.raise_for_status()
        provider = as_response.json().get("data", {}).get("holder")
    result = {"public": True, "provider": provider, "asn": asn,
              "prefix": network.get("prefix"), "source": "RIPEstat"}
    RIPE_CACHE[str(ip)] = (time.time() + 86400, result)
    return result


def nbi(method, path, *, params=None, body=None, files=None, timeout=90):
    if not path.startswith("/") or "://" in path or ".." in path:
        raise ValueError("Ungültiger API-Pfad")
    acs_url = setting("acs_nbi_url", ACS_DEFAULT).rstrip("/")
    response = requests.request(
        method, acs_url + path, params=params, json=body if files is None else None,
        files=files, timeout=timeout,
    )
    content_type = response.headers.get("content-type", "")
    if "json" in content_type and response.content:
        payload = response.json()
    elif response.content:
        payload = {"message": response.text}
    else:
        payload = {"ok": True}
    if not response.ok:
        message = payload.get("message", payload) if isinstance(payload, dict) else payload
        raise RuntimeError(f"GenieACS {response.status_code}: {message}")
    return payload, response.status_code


def nbi_raw(method, path, *, data=None, content_type=None, timeout=90):
    """Call GenieACS endpoints whose payload is JavaScript rather than JSON."""
    if not path.startswith("/") or "://" in path or ".." in path:
        raise ValueError("Ungültiger API-Pfad")
    headers = {"Content-Type": content_type} if content_type else None
    response = requests.request(
        method, setting("acs_nbi_url", ACS_DEFAULT).rstrip("/") + path,
        data=data, headers=headers, timeout=timeout,
    )
    if not response.ok:
        raise RuntimeError(f"GenieACS {response.status_code}: {response.text or 'Anfrage fehlgeschlagen'}")
    return response.text, response.status_code


def resource_name(value, label):
    name = str(value or "").strip()
    if not name or len(name) > 128 or not re.fullmatch(r"[A-Za-z0-9_. -]+", name):
        raise ValueError(f"Ungültiger {label}-Name")
    return name


DEVICE_PROJECTION = "_id,_lastInform,_registered,DeviceID,InternetGatewayDevice.DeviceInfo,InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig,VirtualParameters,Tags"


def parameter_value(data, path, default=None):
    value = data
    for part in path.split("."):
        if not isinstance(value, dict):
            return default
        value = value.get(part)
    if isinstance(value, dict):
        value = value.get("_value", default)
    return default if value is None else value


def normalized_access(value):
    return {"X_AVM-DE_Cable": "Cable", "X_AVM-DE_Mobile": "Mobile",
            "X_AVM-DE_Fiber": "Fiber", "Ethernet": "WAN"}.get(str(value), str(value or "—"))


HEALTH_KEYS_BY_ACCESS = {
    "Cable": ("CableSignalStatus", "CableUpstreamStatus", "CableLockStatus"),
    "DSL": ("DslLinkStatus", "DslSignalStatus", "DslStabilityStatus", "DslCapacityStatus"),
    "Mobile": ("MobileLinkStatus", "MobileRsrpStatus", "MobileRsrqStatus"),
    "Fiber": ("FiberLinkStatus", "FiberRxStatus", "FiberTxStatus", "FiberStabilityStatus"),
}


def device_health(device):
    last = device.get("_lastInform")
    if isinstance(last, dict):
        last = last.get("_value")
    try:
        if datetime.now(timezone.utc).timestamp() - datetime.fromisoformat(str(last).replace("Z", "+00:00")).timestamp() > 7200:
            return "Offline"
    except Exception:
        return "Offline"
    raw_access = parameter_value(device, "InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig.WANAccessType")
    access = normalized_access(raw_access)
    keys = HEALTH_KEYS_BY_ACCESS.get(access, ())
    values = [str(parameter_value(device, f"VirtualParameters.{key}", "")) for key in keys]
    joined = " ".join(values).lower()
    if any(word in joined for word in ("krit", "offline", "lock fehlt")):
        return "Kritisch"
    if any(word in joined for word in ("warn", "auffällig")):
        return "Warnung"
    if any(value and value.lower() not in {"unbekannt", "unknown", "—"} for value in values):
        return "Gut"
    if raw_access == "Ethernet":
        link = str(parameter_value(device, "InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig.PhysicalLinkStatus", ""))
        return "Gut" if link.lower() == "up" else "Kritisch"
    return "Unbekannt"


@app.errorhandler(Exception)
def error_handler(exc):
    if isinstance(exc, HTTPException):
        return jsonify(error=exc.description), exc.code
    app.logger.exception("request failed")
    return jsonify(error=str(exc)), 500


@app.get("/")
def index():
    return render_template("index.html", app_version=APP_VERSION)


@app.get("/api/session")
def get_session():
    return jsonify(
        authenticated=bool(session.get("authenticated")),
        user=session.get("user"),
        displayName=session.get("display_name"),
        role=session.get("role"),
        csrf=session.get("csrf"), version=APP_VERSION,
    )


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    with db() as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE username = ? AND active = 1",
            (str(data.get("username", "")).strip(),),
        ).fetchone()
    if not user or not check_password_hash(user["password_hash"], str(data.get("password", ""))):
        return jsonify(error="Benutzername oder Passwort falsch"), 401
    session.clear()
    session.permanent = True
    session["authenticated"] = True
    session["user_id"] = user["id"]
    session["user"] = user["username"]
    session["display_name"] = user["display_name"]
    session["role"] = user["role"]
    session["csrf"] = os.urandom(24).hex()
    app.logger.info("login user=%s role=%s", user["username"], user["role"])
    return jsonify(
        ok=True, user=user["username"], displayName=user["display_name"],
        role=user["role"], csrf=session["csrf"],
    )


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/users")
@logged_in
@require_roles("admin")
def users_list():
    with db() as connection:
        users = connection.execute(
            "SELECT * FROM users ORDER BY username COLLATE NOCASE"
        ).fetchall()
    return jsonify([user_json(user) for user in users])


@app.post("/api/users")
@logged_in
@require_roles("admin")
def create_user():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    role = str(data.get("role", "viewer"))
    if len(username) < 3:
        return jsonify(error="Benutzername muss mindestens 3 Zeichen lang sein"), 400
    if len(password) < 10:
        return jsonify(error="Passwort muss mindestens 10 Zeichen lang sein"), 400
    if role not in ROLES:
        return jsonify(error="Ungültige Rolle"), 400
    try:
        with db() as connection:
            cursor = connection.execute(
                """INSERT INTO users
                   (username, display_name, password_hash, role, active)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    username,
                    str(data.get("displayName", "")).strip(),
                    generate_password_hash(password),
                    role,
                    1 if data.get("active", True) else 0,
                ),
            )
            user = connection.execute(
                "SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
    except sqlite3.IntegrityError:
        return jsonify(error="Benutzername ist bereits vergeben"), 409
    audit("Benutzer angelegt", username, f"Rolle: {role}")
    app.logger.warning("user=%s created-user=%s role=%s", session["user"], username, role)
    return jsonify(user_json(user)), 201


@app.put("/api/users/<int:user_id>")
@logged_in
@require_roles("admin")
def update_user(user_id):
    data = request.get_json(silent=True) or {}
    with db() as connection:
        current = connection.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if not current:
            return jsonify(error="Benutzer nicht gefunden"), 404
        username = str(data.get("username", current["username"])).strip()
        role = str(data.get("role", current["role"]))
        active = 1 if data.get("active", bool(current["active"])) else 0
        if len(username) < 3 or role not in ROLES:
            return jsonify(error="Benutzername oder Rolle ungültig"), 400
        if user_id == session.get("user_id") and (role != "admin" or not active):
            return jsonify(error="Der eigene Administratorzugang darf nicht deaktiviert oder herabgestuft werden"), 400
        if current["role"] == "admin" and (role != "admin" or not active):
            admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
            ).fetchone()[0]
            if admins <= 1:
                return jsonify(error="Der letzte aktive Administrator kann nicht entfernt werden"), 400
        fields = [username, str(data.get("displayName", current["display_name"])).strip(), role, active]
        password = str(data.get("password", ""))
        if password:
            if len(password) < 10:
                return jsonify(error="Passwort muss mindestens 10 Zeichen lang sein"), 400
            sql = """UPDATE users SET username=?, display_name=?, role=?, active=?,
                     password_hash=?, updated_at=CURRENT_TIMESTAMP WHERE id=?"""
            fields.extend([generate_password_hash(password), user_id])
        else:
            sql = """UPDATE users SET username=?, display_name=?, role=?, active=?,
                     updated_at=CURRENT_TIMESTAMP WHERE id=?"""
            fields.append(user_id)
        try:
            connection.execute(sql, fields)
        except sqlite3.IntegrityError:
            return jsonify(error="Benutzername ist bereits vergeben"), 409
        user = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    audit("Benutzer geändert", username, f"Rolle: {role}, aktiv: {bool(active)}")
    app.logger.warning("user=%s updated-user=%s role=%s", session["user"], username, role)
    return jsonify(user_json(user))


@app.delete("/api/users/<int:user_id>")
@logged_in
@require_roles("admin")
def delete_user(user_id):
    if user_id == session.get("user_id"):
        return jsonify(error="Der eigene Benutzer kann nicht gelöscht werden"), 400
    with db() as connection:
        user = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return jsonify(error="Benutzer nicht gefunden"), 404
        if user["role"] == "admin":
            admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
            ).fetchone()[0]
            if admins <= 1:
                return jsonify(error="Der letzte aktive Administrator kann nicht gelöscht werden"), 400
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
    audit("Benutzer gelöscht", user["username"])
    app.logger.warning("user=%s deleted-user=%s", session["user"], user["username"])
    return jsonify(ok=True)


@app.put("/api/profile/password")
@logged_in
def change_password():
    data = request.get_json(silent=True) or {}
    current_password = str(data.get("currentPassword", ""))
    new_password = str(data.get("newPassword", ""))
    if len(new_password) < 10:
        return jsonify(error="Das neue Passwort muss mindestens 10 Zeichen lang sein"), 400
    with db() as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if not user or not check_password_hash(user["password_hash"], current_password):
            return jsonify(error="Aktuelles Passwort ist falsch"), 400
        connection.execute(
            "UPDATE users SET password_hash=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (generate_password_hash(new_password), user["id"]),
        )
    audit("Eigenes Passwort geändert", session["user"])
    app.logger.info("password-changed user=%s", session["user"])
    return jsonify(ok=True)


@app.get("/api/profile")
@logged_in
def own_profile():
    with db() as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
    if not user:
        return jsonify(error="Benutzer nicht gefunden"), 404
    return jsonify(user_json(user))


@app.put("/api/profile")
@logged_in
def update_own_profile():
    data = request.get_json(silent=True) or {}
    with db() as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if not user:
            return jsonify(error="Benutzer nicht gefunden"), 404
        if not check_password_hash(user["password_hash"], str(data.get("currentPassword", ""))):
            return jsonify(error="Aktuelles Passwort ist falsch"), 400
        username = str(data.get("username", user["username"])).strip()
        display_name = str(data.get("displayName", user["display_name"])).strip()
        if len(username) < 3:
            return jsonify(error="Benutzername muss mindestens 3 Zeichen lang sein"), 400
        try:
            connection.execute(
                """UPDATE users SET username=?, display_name=?,
                   updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                (username, display_name, user["id"]),
            )
        except sqlite3.IntegrityError:
            return jsonify(error="Benutzername ist bereits vergeben"), 409
        updated = connection.execute(
            "SELECT * FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
    session["user"] = updated["username"]
    session["display_name"] = updated["display_name"]
    audit("Eigenes Profil geändert", updated["username"])
    return jsonify(user_json(updated))


@app.get("/api/audit")
@logged_in
@require_roles("admin")
def audit_list():
    limit = min(max(int(request.args.get("limit", 200)), 1), 1000)
    with db() as connection:
        rows = connection.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify([dict(row) for row in rows])


@app.post("/api/device/bulk-refresh")
@logged_in
@require_roles("admin", "operator")
def bulk_refresh():
    data = request.get_json(silent=True) or {}
    device_ids = list(dict.fromkeys(data.get("deviceIds", [])))
    object_name = str(data.get("objectName", "InternetGatewayDevice.")).strip()
    if not device_ids or len(device_ids) > 50:
        return jsonify(error="Bitte 1 bis 50 Geräte auswählen"), 400
    if not object_name.startswith(("InternetGatewayDevice.", "Device.")):
        return jsonify(error="Ungültiger Objektpfad"), 400
    results = []
    for device_id in device_ids:
        try:
            payload, status = nbi(
                "POST",
                f"/devices/{quote(str(device_id), safe='')}/tasks",
                params={"connection_request": ""} if data.get("connectionRequest", False) else None,
                body={"name": "refreshObject", "objectName": object_name},
            )
            results.append({"deviceId": device_id, "ok": True, "status": status, "task": payload})
        except Exception as exc:
            results.append({"deviceId": device_id, "ok": False, "error": str(exc)})
    successes = sum(1 for result in results if result["ok"])
    audit("Mehrfach-Aktualisierung", f"{successes}/{len(results)} Geräte", object_name)
    return jsonify(total=len(results), successful=successes, results=results)


@app.get("/api/devices")
@logged_in
def devices():
    limit = min(max(int(request.args.get("limit", 10)), 1), 50)
    skip = max(int(request.args.get("skip", 0)), 0)
    search = request.args.get("search", "").strip()
    access = request.args.get("access", "").strip()
    clauses = []
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        clauses.append({"$or": [
            {"_id": regex}, {"VirtualParameters.CustomerNumber._value": regex},
            {"InternetGatewayDevice.DeviceInfo.ModelName._value": regex},
            {"InternetGatewayDevice.DeviceInfo.SerialNumber._value": regex},
            {"InternetGatewayDevice.DeviceInfo.Manufacturer._value": regex},
        ]})
    if access:
        raw_access = {"Cable": "X_AVM-DE_Cable", "Mobile": "X_AVM-DE_Mobile",
                      "Fiber": "X_AVM-DE_Fiber", "WAN": "Ethernet"}.get(access, access)
        clauses.append({"InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig.WANAccessType._value": raw_access})
    query = clauses[0] if len(clauses) == 1 else ({"$and": clauses} if clauses else None)
    params = {"projection": DEVICE_PROJECTION, "limit": limit, "skip": skip}
    if query:
        params["query"] = json.dumps(query, separators=(",", ":"))
    response = requests.get(setting("acs_nbi_url", ACS_DEFAULT).rstrip("/") + "/devices", params=params, timeout=30)
    if not response.ok:
        raise RuntimeError(f"GenieACS {response.status_code}: Geräteliste konnte nicht geladen werden")
    return jsonify(list=response.json(), total=int(response.headers.get("total", 0)), limit=limit, skip=skip)


@app.get("/api/devices/summary")
@logged_in
def devices_summary():
    data, _ = nbi("GET", "/devices", params={"projection": DEVICE_PROJECTION})
    now = datetime.now(timezone.utc).timestamp()
    online, attention = [], []
    media = {"Cable": 0, "DSL": 0, "Mobile": 0, "Fiber": 0, "WAN": 0, "Andere": 0}
    health = {"Gut": 0, "Warnung": 0, "Kritisch": 0, "Offline": 0, "Unbekannt": 0}
    for device_item in data:
        access = normalized_access(parameter_value(device_item, "InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig.WANAccessType"))
        media[access if access in media else "Andere"] += 1
        last = device_item.get("_lastInform")
        if isinstance(last, dict):
            last = last.get("_value")
        try:
            is_online = now - datetime.fromisoformat(str(last).replace("Z", "+00:00")).timestamp() < 600
        except Exception:
            is_online = False
        if is_online:
            online.append(device_item)
        health_status = device_health(device_item)
        health[health_status if health_status in health else "Unbekannt"] += 1
        if health_status in {"Warnung", "Kritisch", "Offline"}:
            attention.append(device_item)
    return jsonify(total=len(data), online=len(online), attention=len(attention), media=media, health=health,
                   onlineDevices=online, attentionDevices=attention)


@app.get("/api/traffic")
@logged_in
def traffic_history():
    # AVM uses the standard WANCommonInterfaceConfig counters for DOCSIS, DSL,
    # mobile and fiber, but the active WANDevice instance is not guaranteed to
    # be number 1. Fetch the WANDevice tree and add all populated interfaces.
    projection = "_id,InternetGatewayDevice.WANDevice"
    devices_data, _ = nbi("GET", "/devices", params={"projection": projection})
    bucket = int(time.time() // 300 * 300)
    total_received = total_sent = 0
    media_delta = {}
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for device_item in devices_data:
            device_id = device_item.get("_id", "")
            wan_devices = (device_item.get("InternetGatewayDevice", {}).get("WANDevice", {}) or {})
            interfaces = []
            for instance, wan_device in wan_devices.items():
                if str(instance).startswith("_") or not isinstance(wan_device, dict):
                    continue
                common = wan_device.get("WANCommonInterfaceConfig", {}) or {}
                def common_value(name, default=None):
                    parameter = common.get(name, default)
                    return parameter.get("_value", default) if isinstance(parameter, dict) else parameter
                received_value = common_value("TotalBytesReceived")
                sent_value = common_value("TotalBytesSent")
                if received_value is None and sent_value is None:
                    continue
                interfaces.append((
                    normalized_access(common_value("WANAccessType", "Andere")),
                    int(received_value or 0), int(sent_value or 0)
                ))
            # Keep one counter row per CPE. Summing avoids silently omitting a
            # second active WAN interface while still handling counter resets.
            access = interfaces[0][0] if interfaces else normalized_access(
                parameter_value(device_item, "InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig.WANAccessType")
            )
            received = sum(item[1] for item in interfaces)
            sent = sum(item[2] for item in interfaces)
            old = connection.execute("SELECT received, sent FROM traffic_counters WHERE device_id=?", (device_id,)).fetchone()
            delta_received = max(received - old["received"], 0) if old else 0
            delta_sent = max(sent - old["sent"], 0) if old else 0
            total_received += delta_received
            total_sent += delta_sent
            media_delta.setdefault(access, {"received": 0, "sent": 0})
            media_delta[access]["received"] += delta_received
            media_delta[access]["sent"] += delta_sent
            connection.execute("""INSERT INTO device_traffic_samples(device_id,bucket,timestamp,received,sent)
                VALUES(?,?,?,?,?) ON CONFLICT(device_id,bucket) DO UPDATE SET
                received=received+excluded.received, sent=sent+excluded.sent""",
                (device_id, bucket, datetime.fromtimestamp(bucket, timezone.utc).isoformat(),
                 delta_received, delta_sent))
            connection.execute("""INSERT INTO traffic_counters(device_id, access_type, received, sent, updated_at)
                VALUES(?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET access_type=excluded.access_type,
                received=excluded.received, sent=excluded.sent, updated_at=excluded.updated_at""",
                (device_id, access, received, sent, datetime.now(timezone.utc).isoformat()))
        existing = connection.execute("SELECT received, sent, media_json FROM traffic_samples WHERE bucket=?", (bucket,)).fetchone()
        if existing:
            combined = json.loads(existing["media_json"] or "{}")
            for access, values in media_delta.items():
                combined.setdefault(access, {"received": 0, "sent": 0})
                combined[access]["received"] += values["received"]
                combined[access]["sent"] += values["sent"]
            connection.execute("UPDATE traffic_samples SET received=received+?, sent=sent+?, media_json=? WHERE bucket=?",
                               (total_received, total_sent, json.dumps(combined), bucket))
        else:
            connection.execute("INSERT INTO traffic_samples(bucket,timestamp,received,sent,media_json) VALUES(?,?,?,?,?)",
                               (bucket, datetime.fromtimestamp(bucket, timezone.utc).isoformat(), total_received, total_sent, json.dumps(media_delta)))
        connection.execute("DELETE FROM traffic_samples WHERE bucket < ?", (bucket - 30 * 86400,))
        connection.execute("DELETE FROM device_traffic_samples WHERE bucket < ?", (bucket - 30 * 86400,))
        rows = selected_traffic_rows(connection, "traffic_samples")
    return jsonify(rows)


TRAFFIC_RANGES = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}


def selected_traffic_rows(connection, table, device_id=None):
    selected = request.args.get("range", "24h") if has_request_context() else "24h"
    seconds = TRAFFIC_RANGES.get(selected, TRAFFIC_RANGES["24h"])
    interval = 300 if seconds <= 86400 else 1800 if seconds <= 604800 else 7200
    cutoff = int(time.time()) - seconds
    where = "bucket >= ?"
    params = [cutoff]
    if device_id is not None:
        where += " AND device_id = ?"
        params.append(device_id)
    rows = connection.execute(f"""SELECT CAST(bucket / ? AS INTEGER) * ? AS grouped_bucket,
        SUM(received) AS received, SUM(sent) AS sent FROM {table}
        WHERE {where} GROUP BY grouped_bucket ORDER BY grouped_bucket""",
        [interval, interval, *params]).fetchall()
    return [{"timestamp": datetime.fromtimestamp(row["grouped_bucket"], timezone.utc).isoformat(),
             "received": row["received"], "sent": row["sent"]} for row in rows]


@app.get("/api/device/traffic")
@logged_in
def device_traffic_history():
    device_id = request.args.get("id", "")
    if not device_id:
        return jsonify(error="Geräte-ID fehlt"), 400
    with db() as connection:
        return jsonify(selected_traffic_rows(connection, "device_traffic_samples", device_id))


@app.get("/api/traffic/media")
@logged_in
def traffic_by_access_medium():
    selected = request.args.get("range", "24h")
    seconds = TRAFFIC_RANGES.get(selected, TRAFFIC_RANGES["24h"])
    cutoff = int(time.time()) - seconds
    totals = {}
    with db() as connection:
        rows = connection.execute(
            "SELECT media_json FROM traffic_samples WHERE bucket >= ?", (cutoff,)
        ).fetchall()
    for row in rows:
        try:
            media = json.loads(row["media_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            continue
        for raw_access, values in media.items():
            access = normalized_access(raw_access)
            item = totals.setdefault(access, {"received": 0, "sent": 0})
            item["received"] += max(int(values.get("received", 0) or 0), 0)
            item["sent"] += max(int(values.get("sent", 0) or 0), 0)
    return jsonify(range=selected, media={
        access: {**values, "total": values["received"] + values["sent"]}
        for access, values in totals.items()
    })


@app.get("/api/device")
@logged_in
def device():
    device_id = request.args.get("id", "")
    if not device_id:
        return jsonify(error="Geräte-ID fehlt"), 400
    query = json.dumps({"_id": device_id}, separators=(",", ":"))
    data, _ = nbi("GET", "/devices", params={"query": query})
    if not data:
        return jsonify(error="Gerät nicht gefunden"), 404
    return jsonify(data[0])


UDP_ROOT = "InternetGatewayDevice.X_AVM-DE_DiagnosticTools.IPLayerCapacity"


def udp_result_values(value):
    text = str(value or "")
    try:
        payload = json.loads(text)
        output = payload.get("Output", {})
        summary = output.get("Summary", {})
        at_max = output.get("AtMax", {})
        intervals = output.get("IncrementalResult", [])
        return {
            "raw": text, "status": output.get("Status"),
            "avg": summary.get("IPLayerCapacitySummary"),
            "min": min((row.get("IPLayerCapacity", 0) for row in intervals), default=None),
            "max": at_max.get("MaxIPLayerCapacity"),
            "unit": "Mbit/s",
            "points": [{"second": row.get("Seconds"), "capacity": row.get("IPLayerCapacity"),
                        "delivered": row.get("DeliveredPercent"), "loss": row.get("LossRatio")}
                       for row in intervals],
            "summary": summary, "error": payload.get("ErrorMessage", ""),
        }
    except (ValueError, TypeError, AttributeError):
        pass
    def number(name):
        match = re.search(rf"\b{name}\s+([0-9]+(?:[.,][0-9]+)?)", text, re.I)
        return float(match.group(1).replace(",", ".")) if match else None
    return {"raw": text, "avg": number("AVG"), "min": number("MIN"), "max": number("MAX"), "unit": "kbit/s", "points": []}


@app.get("/api/udpst/settings")
@logged_in
@require_roles("admin")
def udpst_settings_get():
    return jsonify(
        server=setting("udpst_server"), port=int(setting("udpst_port", "25000")),
        downstreamDuration=int(setting("udpst_downstream_duration", "10")),
        upstreamDuration=int(setting("udpst_upstream_duration", "0")),
    )


@app.put("/api/udpst/settings")
@logged_in
@require_roles("admin")
def udpst_settings_put():
    data = request.get_json(silent=True) or {}
    server = str(data.get("server", "")).strip()
    port = int(data.get("port", 25000))
    downstream = int(data.get("downstreamDuration", 30))
    upstream = int(data.get("upstreamDuration", 0))
    if not server:
        return jsonify(error="UDPST-Messserver fehlt"), 400
    if not 1 <= port <= 65535 or not 5 <= downstream <= 30:
        return jsonify(error="Port oder Testdauer ungültig"), 400
    save_setting("udpst_server", server)
    save_setting("udpst_port", port)
    save_setting("udpst_downstream_duration", downstream)
    save_setting("udpst_upstream_duration", upstream)
    audit("udpst.settings.update", server, f"port={port}, down={downstream}, up={upstream}")
    return jsonify(ok=True)


@app.post("/api/device/udpst/start")
@logged_in
@require_roles("admin", "operator")
def udpst_start():
    data = request.get_json(silent=True) or {}
    device_id = str(data.get("deviceId", ""))
    server = setting("udpst_server")
    if not device_id:
        return jsonify(error="Geräte-ID fehlt"), 400
    if not server:
        return jsonify(error="UDPST-Messserver muss zuerst unter Konfiguration hinterlegt werden"), 400
    direction = str(data.get("direction", "downstream"))
    duration = int(data.get("duration", setting("udpst_downstream_duration", "10")))
    downstream = duration if direction == "downstream" else 0
    upstream = duration if direction == "upstream" else 0
    port = int(setting("udpst_port", "25000"))
    if direction not in {"downstream", "upstream"} or not 5 <= duration <= 30:
        return jsonify(error="Die Testdauer muss zwischen 5 und 30 Sekunden liegen"), 400
    with db() as connection:
        active = connection.execute("SELECT id FROM udp_tests WHERE device_id=? AND state='running' AND ends_at>? ORDER BY id DESC LIMIT 1", (device_id, int(time.time()))).fetchone()
        if active:
            return jsonify(error="Für dieses Gerät läuft bereits ein UDPST-Test"), 409
    config_values = [
        [f"{UDP_ROOT}.Config.Host", server, "xsd:string"],
        [f"{UDP_ROOT}.Config.Port", port, "xsd:unsignedInt"],
        [f"{UDP_ROOT}.Config.Role", "Receiver" if direction == "downstream" else "Sender", "xsd:string"],
        [f"{UDP_ROOT}.Config.TestIntervalSecs", duration, "xsd:unsignedInt"],
        [f"{UDP_ROOT}.Config.TestSubIntervalSecs", 1, "xsd:unsignedInt"],
        [f"{UDP_ROOT}.Config.ProtocolVersion", "Any", "xsd:string"],
    ]
    # Keep configuration and trigger in distinct CWMP transactions.  AVM may
    # execute command-like parameters while processing SetParameterValues, so
    # Control.Start must never share a task with Config.Host and its settings.
    config_task, _ = nbi(
        "POST", f"/devices/{quote(device_id, safe='')}/tasks",
        params={"connection_request": ""},
        body={"name": "setParameterValues", "parameterValues": config_values},
    )
    start_task, _ = nbi(
        "POST", f"/devices/{quote(device_id, safe='')}/tasks",
        params={"connection_request": ""},
        body={"name": "setParameterValues", "parameterValues": [
            [f"{UDP_ROOT}.Control.Start", True, "xsd:boolean"],
        ]},
    )
    started = int(time.time())
    with db() as connection:
        cursor = connection.execute("""INSERT INTO udp_tests
            (device_id, started_at, ends_at, downstream_duration, upstream_duration, created_by)
            VALUES (?, ?, ?, ?, ?, ?)""", (device_id, started, started + downstream + upstream,
            downstream, upstream, session.get("user", "")))
        test_id = cursor.lastrowid
    audit("udpst.start", device_id, f"server={server}, port={port}, direction={direction}, duration={duration}")
    return jsonify(ok=True, id=test_id, startedAt=started, endsAt=started + downstream + upstream,
                   configTask=config_task, startTask=start_task)


@app.get("/api/device/udpst")
@logged_in
def udpst_status():
    device_id = request.args.get("id", "")
    with db() as connection:
        row = connection.execute("SELECT * FROM udp_tests WHERE device_id=? ORDER BY id DESC LIMIT 1", (device_id,)).fetchone()
    if not row:
        return jsonify(state="idle", configured=bool(setting("udpst_server")))
    item = dict(row)
    now = int(time.time())
    if item["state"] == "running" and now >= item["ends_at"]:
        if not item["refreshed"]:
            nbi("POST", f"/devices/{quote(device_id, safe='')}/tasks", params={"connection_request": ""},
                body={"name": "refreshObject", "objectName": UDP_ROOT})
        query = json.dumps({"_id": device_id}, separators=(",", ":"))
        devices, _ = nbi("GET", "/devices", params={"query": query, "projection": UDP_ROOT})
        result = parameter_value(devices[0], f"{UDP_ROOT}.Result.Result", "") if devices else ""
        state_value = parameter_value(devices[0], f"{UDP_ROOT}.Control.State", "") if devices else ""
        with db() as connection:
            connection.execute("UPDATE udp_tests SET state='complete', result=?, refreshed=1 WHERE id=?", (str(result), item["id"]))
        item.update(state="complete", result=str(result), refreshed=1, deviceState=state_value)
    return jsonify(id=item["id"], state=item["state"], startedAt=item["started_at"], endsAt=item["ends_at"],
                   downstreamDuration=item["downstream_duration"], upstreamDuration=item["upstream_duration"],
                   result=udp_result_values(item.get("result")), configured=bool(setting("udpst_server")))


DIAGNOSTIC_TYPES = {
    "ping": ("InternetGatewayDevice.IPPingDiagnostics", "IPPingDiagnostics"),
    "quick": ("InternetGatewayDevice.IPPingDiagnostics", "Schnellprüfung"),
    "lan": ("InternetGatewayDevice.LANDevice", "LAN-Diagnose"),
    "wifi": ("InternetGatewayDevice.LANDevice", "WLAN-Diagnose"),
    "voice": ("InternetGatewayDevice.Services.VoiceService", "Telefoniediagnose"),
}


def diagnostic_snapshot(device_data, kind):
    details = []
    def add(label, status, value):
        details.append({"label": label, "status": status, "value": value})
    lan_devices = device_data.get("InternetGatewayDevice", {}).get("LANDevice", {}) or {}
    if kind in {"lan", "quick"}:
        active_hosts = ethernet_hosts = ports_up = ports_total = errors = 0
        for key, lan in lan_devices.items():
            if str(key).startswith("_") or not isinstance(lan, dict):
                continue
            for hid, host in (lan.get("Hosts", {}).get("Host", {}) or {}).items():
                if str(hid).startswith("_") or not isinstance(host, dict):
                    continue
                if parameter_value(host, "Active", False):
                    active_hosts += 1
                    if str(parameter_value(host, "InterfaceType", "")).lower() == "ethernet":
                        ethernet_hosts += 1
            for iid, interface in (lan.get("LANEthernetInterfaceConfig", {}) or {}).items():
                if str(iid).startswith("_") or not isinstance(interface, dict):
                    continue
                errors += int(parameter_value(interface, "Stats.ErrorsSent", 0) or 0)
                errors += int(parameter_value(interface, "Stats.ErrorsReceived", 0) or 0)
                ports = interface.get("X_AVM-DE_EthPort", {}) or {}
                for pid, port in ports.items():
                    if str(pid).startswith("_") or not isinstance(port, dict):
                        continue
                    ports_total += 1
                    ports_up += str(parameter_value(port, "Linkstate", "")).lower() == "up"
        add("Aktive Ethernet-Geräte", "good", ethernet_hosts)
        add("LAN-Ports", "good" if ports_up else "warn", f"{ports_up} von {ports_total} verbunden")
        add("LAN-Fehlerzähler", "good" if errors == 0 else "warn", errors)
        add("Aktive Heimnetzgeräte", "good", active_hosts)
    if kind in {"wifi", "quick"}:
        radios = clients = wifi_errors = 0
        for key, lan in lan_devices.items():
            if str(key).startswith("_") or not isinstance(lan, dict):
                continue
            for wid, wifi in (lan.get("WLANConfiguration", {}) or {}).items():
                if str(wid).startswith("_") or not isinstance(wifi, dict):
                    continue
                radios += parameter_value(wifi, "Enable", False) is True
                wifi_errors += int(parameter_value(wifi, "Stats.ErrorsSent", 0) or 0)
                wifi_errors += int(parameter_value(wifi, "Stats.ErrorsReceived", 0) or 0)
                for cid, client in (wifi.get("AssociatedDevice", {}) or {}).items():
                    if not str(cid).startswith("_") and isinstance(client, dict) and parameter_value(client, "AssociatedDeviceAuthenticationState", False):
                        clients += 1
        add("Aktive WLAN-Instanzen", "good" if radios else "warn", radios)
        add("Verbundene WLAN-Clients", "good", clients)
        add("WLAN-Fehlerzähler", "good" if wifi_errors == 0 else "warn", wifi_errors)
    if kind in {"voice", "quick"}:
        registered = failed = dropped = lost = 0
        services = device_data.get("InternetGatewayDevice", {}).get("Services", {}).get("VoiceService", {}) or {}
        for sid, service in services.items():
            if str(sid).startswith("_") or not isinstance(service, dict):
                continue
            for pid, profile in (service.get("VoiceProfile", {}) or {}).items():
                if str(pid).startswith("_") or not isinstance(profile, dict):
                    continue
                for lid, line in (profile.get("Line", {}) or {}).items():
                    if str(lid).startswith("_") or not isinstance(line, dict) or not parameter_value(line, "DirectoryNumber", ""):
                        continue
                    status = str(parameter_value(line, "Status", ""))
                    registered += status == "Up"
                    failed += status not in {"", "Up"}
                    dropped += int(parameter_value(line, "Stats.CallsDropped", 0) or 0)
                    lost += int(parameter_value(line, "Stats.PacketsLost", 0) or 0)
        add("Registrierte Rufnummern", "good" if registered and not failed else "warn", registered)
        add("Fehlerhafte Rufnummern", "good" if failed == 0 else "bad", failed)
        add("Verlorene Anrufe", "good" if dropped == 0 else "warn", dropped)
        add("Verlorene RTP-Pakete", "good" if lost == 0 else "warn", lost)
    return {"details": details, "summary": "good" if all(x["status"] == "good" for x in details) else "warn"}


def diagnostic_active_result(device_data, kind, root):
    state_value = str(parameter_value(device_data, f"{root}.DiagnosticsState", ""))
    text_result = str(parameter_value(device_data, f"{root}.Result", "") or "")
    if kind in {"dns", "traceroute"} and "not available" in text_result.lower():
        return "failed", {"diagnosticState": state_value, "result": text_result,
                           "reason": "Diese Diagnose wird vom Gerät beziehungsweise der Firmware nicht bereitgestellt."}
    if state_value in {"Requested", "None", ""}:
        return "running", {"diagnosticState": state_value or "Requested"}
    if kind in {"ping", "quick"}:
        success = int(parameter_value(device_data, f"{root}.SuccessCount", 0) or 0)
        failures = int(parameter_value(device_data, f"{root}.FailureCount", 0) or 0)
        result = {"diagnosticState": state_value, "success": success, "failures": failures,
                  "min": parameter_value(device_data, f"{root}.MinimumResponseTime"),
                  "avg": parameter_value(device_data, f"{root}.AverageResponseTime"),
                  "max": parameter_value(device_data, f"{root}.MaximumResponseTime")}
        if kind == "quick":
            result.update(diagnostic_snapshot(device_data, "quick"))
        return ("complete" if state_value == "Complete" else "failed"), result
    result = {"diagnosticState": state_value, "result": text_result}
    return ("complete" if state_value == "Complete" else "failed"), result


@app.post("/api/device/diagnostics/start")
@logged_in
@require_roles("admin", "operator")
def start_diagnostic():
    data = request.get_json(silent=True) or {}
    device_id, kind = data.get("deviceId", ""), data.get("kind", "")
    target = str(data.get("target", "")).strip() or "1.1.1.1"
    if not device_id or kind not in DIAGNOSTIC_TYPES:
        return jsonify(error="Gerät oder Diagnoseart ungültig"), 400
    root, _ = DIAGNOSTIC_TYPES[kind]
    with db() as connection:
        cursor = connection.execute("INSERT INTO diagnostic_jobs(device_id,kind,target,root,started_at,created_by) VALUES(?,?,?,?,?,?)",
                                    (device_id, kind, target, root, int(time.time()), session.get("user", "")))
        job_id = cursor.lastrowid
    encoded = quote(device_id, safe="")
    try:
        if kind in {"ping", "quick"}:
            values = [[root + ".Host", target, "xsd:string"], [root + ".NumberOfRepetitions", 4, "xsd:unsignedInt"],
                      [root + ".Timeout", 3000, "xsd:unsignedInt"], [root + ".DataBlockSize", 56, "xsd:unsignedInt"],
                      [root + ".DiagnosticsState", "Requested", "xsd:string"]]
            nbi("POST", f"/devices/{encoded}/tasks", params={"connection_request": ""}, body={"name": "setParameterValues", "parameterValues": values})
        else:
            nbi("POST", f"/devices/{encoded}/tasks", params={"connection_request": ""}, body={"name": "refreshObject", "objectName": root})
            query = json.dumps({"_id": device_id}, separators=(",", ":"))
            devices, _ = nbi("GET", "/devices", params={"query": query})
            result = diagnostic_snapshot(devices[0], kind) if devices else {"details": []}
            with db() as connection:
                connection.execute("UPDATE diagnostic_jobs SET state='complete', result=?, refreshed=1 WHERE id=?", (json.dumps(result), job_id))
        audit("Diagnose gestartet", device_id, f"{kind}: {target}")
        return jsonify(id=job_id, state="running" if kind in {"ping", "quick"} else "complete"), 202
    except Exception as exc:
        with db() as connection:
            connection.execute("UPDATE diagnostic_jobs SET state='failed', error=? WHERE id=?", (str(exc), job_id))
        return jsonify(error=str(exc), id=job_id), 502


@app.get("/api/device/diagnostics")
@logged_in
def diagnostic_status():
    device_id = request.args.get("id", "")
    with db() as connection:
        rows = connection.execute("SELECT * FROM diagnostic_jobs WHERE device_id=? ORDER BY id DESC LIMIT 20", (device_id,)).fetchall()
    output = []
    for row in rows:
        item = dict(row)
        if item["state"] == "running" and int(time.time()) - item["started_at"] >= 2:
            try:
                encoded = quote(device_id, safe="")
                now = int(time.time())
                if item["kind"] in {"lan", "wifi", "voice"}:
                    query = json.dumps({"_id": device_id}, separators=(",", ":"))
                    devices, _ = nbi("GET", "/devices", params={"query": query})
                    result = diagnostic_snapshot(devices[0], item["kind"]) if devices else {"details": []}
                    with db() as connection:
                        connection.execute("UPDATE diagnostic_jobs SET state='complete', result=?, refreshed=? WHERE id=?",
                                           (json.dumps(result), now, item["id"]))
                    item.update(state="complete", result=json.dumps(result), refreshed=now)
                elif item["refreshed"] <= 1 or now - item["refreshed"] >= 5 or now - item["started_at"] > 90:
                    nbi("POST", f"/devices/{encoded}/tasks", params={"connection_request": ""}, body={"name": "refreshObject", "objectName": item["root"]})
                    query = json.dumps({"_id": device_id}, separators=(",", ":"))
                    devices, _ = nbi("GET", "/devices", params={"query": query})
                    state_value, result = diagnostic_active_result(devices[0], item["kind"], item["root"]) if devices else ("failed", {})
                    error = item.get("error", "")
                    if state_value == "running" and now - item["started_at"] > 90:
                        state_value = "failed"
                        error = "Zeitüberschreitung: Die FRITZ!Box hat innerhalb von 90 Sekunden keinen Abschlussstatus geliefert."
                    with db() as connection:
                        connection.execute("UPDATE diagnostic_jobs SET state=?, result=?, refreshed=?, error=? WHERE id=?",
                                           (state_value, json.dumps(result), now, error, item["id"]))
                    item.update(state=state_value, result=json.dumps(result), refreshed=now, error=error)
            except Exception as exc:
                item["error"] = str(exc)
        item["result"] = json.loads(item.get("result") or "{}")
        output.append(item)
    return jsonify(output)


@app.delete("/api/device/diagnostics/<int:job_id>")
@logged_in
@require_roles("admin", "operator")
def delete_diagnostic(job_id):
    with db() as connection:
        row = connection.execute("SELECT device_id, kind, state FROM diagnostic_jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            return jsonify(error="Diagnoseauftrag nicht gefunden"), 404
        if row["state"] == "running":
            return jsonify(error="Laufende Diagnoseaufträge können nicht gelöscht werden"), 409
        connection.execute("DELETE FROM diagnostic_jobs WHERE id=?", (job_id,))
    audit("Diagnose gelöscht", row["device_id"], f"Auftrag {job_id}: {row['kind']}")
    return jsonify(ok=True)


@app.post("/api/device/action")
@logged_in
@require_roles("admin", "operator")
def device_action():
    data = request.get_json(silent=True) or {}
    device_id = data.get("deviceId", "")
    action = data.get("action", "")
    usp_prefix = "InternetGatewayDevice.ManagementServer.X_AVM-DE_USPController"
    usp_object = str(data.get("objectName", "")).startswith(usp_prefix)
    usp_values = any(isinstance(value, list) and value and str(value[0]).startswith(usp_prefix)
                     for value in data.get("parameterValues", []))
    if (usp_object or usp_values) and session.get("role") != "admin":
        return jsonify(error="USP-Controller dürfen ausschließlich von Administratoren geändert werden"), 403
    if action in {"factoryReset", "deleteDevice"} and session.get("role") != "admin":
        return jsonify(error="Diese kritische Aktion ist Administratoren vorbehalten"), 403
    encoded = quote(device_id, safe="")
    if not device_id:
        return jsonify(error="Geräte-ID fehlt"), 400
    tasks = {
        "refresh": {"name": "refreshObject", "objectName": data.get("objectName", "")},
        "set": {"name": "setParameterValues", "parameterValues": data.get("parameterValues", [])},
        "addObject": {"name": "addObject", "objectName": str(data.get("objectName", "")).rstrip("."),
                      "parameterValues": data.get("parameterValues", [])},
        "deleteObject": {"name": "deleteObject", "objectName": data.get("objectName", "")},
        "reboot": {"name": "reboot"},
        "factoryReset": {"name": "factoryReset"},
        "download": {"name": "download", "file": data.get("file", ""), "fileType": data.get("fileType", "1 Firmware Upgrade Image")},
        "provisions": {"name": "provisions", "provisions": data.get("provisions", [])},
    }
    if action in tasks:
        task = tasks[action]
        if action in {"refresh", "addObject", "deleteObject"} and not task["objectName"]:
            return jsonify(error="Objektpfad fehlt"), 400
        payload, status = nbi("POST", f"/devices/{encoded}/tasks", params={"connection_request": ""} if data.get("connectionRequest", True) else None, body=task)
        audit(f"Geräteaktion: {action}", device_id, task.get("objectName", task.get("file", "")))
        app.logger.warning("user=%s device=%s action=%s", session.get("user"), device_id, action)
        return jsonify(payload), status
    if action == "addTag":
        payload, status = nbi("POST", f"/devices/{encoded}/tags/{quote(str(data.get('tag', '')), safe='')}")
    elif action == "deleteTag":
        payload, status = nbi("DELETE", f"/devices/{encoded}/tags/{quote(str(data.get('tag', '')), safe='')}")
    elif action == "deleteDevice":
        payload, status = nbi("DELETE", f"/devices/{encoded}")
    else:
        return jsonify(error="Unbekannte Aktion"), 400
    audit(f"Geräteaktion: {action}", device_id, data.get("tag", ""))
    app.logger.warning("user=%s device=%s action=%s", session.get("user"), device_id, action)
    return jsonify(payload), status


ACCESS_MODE_PATH = re.compile(
    r"^InternetGatewayDevice\.WANDevice\.([1-9][0-9]*)\.WANCommonInterfaceConfig\."
    r"X_AVM-DE_InternetConnectionLinkType$"
)


@app.post("/api/device/access-mode")
@logged_in
@require_roles("admin", "operator")
def device_access_mode():
    data = request.get_json(silent=True) or {}
    device_id = str(data.get("deviceId", "")).strip()
    path = str(data.get("path", "")).strip()
    mode = str(data.get("mode", "")).strip().upper()
    match = ACCESS_MODE_PATH.fullmatch(path)
    if not device_id or not match:
        return jsonify(error="Gerät oder Parameterpfad ungültig"), 400
    if mode not in {"RBE", "PPPOE"}:
        return jsonify(error="Zulässig sind ausschließlich RBE und PPPoE"), 400
    if data.get("confirmed") is not True:
        return jsonify(error="Die Sicherheitsabfrage wurde nicht bestätigt"), 400

    query = json.dumps({"_id": device_id}, separators=(",", ":"))
    devices, _ = nbi("GET", "/devices", params={"query": query, "projection": "InternetGatewayDevice.WANDevice"})
    if not devices:
        return jsonify(error="Gerät nicht gefunden"), 404
    device_data = devices[0]
    wan_id = match.group(1)
    wan = device_data.get("InternetGatewayDevice", {}).get("WANDevice", {}).get(wan_id, {}) or {}
    parameter = (wan.get("WANCommonInterfaceConfig", {}) or {}).get("X_AVM-DE_InternetConnectionLinkType")
    if not isinstance(parameter, dict) or parameter.get("_writable") is not True:
        return jsonify(error="Die Zugangsart ist auf diesem Gerät nicht per TR-069 änderbar"), 409
    current = str(parameter.get("_value", "")).strip().upper()
    if current == mode:
        return jsonify(error="Die gewählte Zugangsart ist bereits aktiv"), 409

    credential_values = []
    if mode == "PPPOE":
        username = str(data.get("username", "")).strip()
        password = str(data.get("password", ""))
        if not username or not password:
            return jsonify(error="Für PPPoE werden Benutzername und Kennwort benötigt"), 400
        if len(username) > 64 or len(password) > 64:
            return jsonify(error="PPPoE-Benutzername und Kennwort dürfen maximal 64 Zeichen lang sein"), 400
        ppp_base = ""
        for connection_device_id, connection_device in (wan.get("WANConnectionDevice", {}) or {}).items():
            if not isinstance(connection_device, dict):
                continue
            for instance, connection in (connection_device.get("WANPPPConnection", {}) or {}).items():
                user_node = connection.get("Username") if isinstance(connection, dict) else None
                password_node = connection.get("Password") if isinstance(connection, dict) else None
                if isinstance(user_node, dict) and user_node.get("_writable") is True and isinstance(password_node, dict) and password_node.get("_writable") is True:
                    ppp_base = f"InternetGatewayDevice.WANDevice.{wan_id}.WANConnectionDevice.{connection_device_id}.WANPPPConnection.{instance}"
                    break
            if ppp_base:
                break
        if not ppp_base:
            return jsonify(error="PPPoE kann erst aktiviert werden, wenn ein beschreibbares PPP-Profil vorhanden ist"), 409
        credential_values.extend([
            [f"{ppp_base}.Username", username, "xsd:string"],
            [f"{ppp_base}.Password", password, "xsd:string"],
        ])

    requested = "PPPoE" if mode == "PPPOE" else "RBE"
    credentials_task = None
    if credential_values:
        credentials_task, _ = nbi(
            "POST", f"/devices/{quote(device_id, safe='')}/tasks",
            params={"connection_request": ""},
            body={"name": "setParameterValues", "parameterValues": credential_values},
        )
        credentials_task_id = credentials_task.get("_id") if isinstance(credentials_task, dict) else None
        if not credentials_task_id:
            return jsonify(error="Der Auftrag für die PPPoE-Zugangsdaten konnte nicht überwacht werden; es wurde nicht umgeschaltet"), 502
        completed = False
        for _ in range(20):
            fault_query = json.dumps({"_id": "task_" + str(credentials_task_id)}, separators=(",", ":"))
            faults, _ = nbi("GET", "/faults", params={"query": fault_query})
            if faults:
                fault = faults[0]
                detail = fault.get("detail", {}) if isinstance(fault, dict) else {}
                message = detail.get("message") if isinstance(detail, dict) else None
                return jsonify(error=f"PPPoE-Zugangsdaten wurden von der FRITZ!Box abgelehnt: {message or 'unbekannter Gerätefehler'}"), 409
            task_query = json.dumps({"_id": credentials_task_id}, separators=(",", ":"))
            pending, _ = nbi("GET", "/tasks", params={"query": task_query})
            if not pending:
                completed = True
                break
            time.sleep(0.75)
        if not completed:
            return jsonify(error="Zeitüberschreitung beim Übertragen der PPPoE-Zugangsdaten; die Zugangsart wurde nicht geändert"), 504
        audit("PPPoE-Zugangsdaten übertragen", device_id, "Benutzername und Kennwort erfolgreich gesetzt")

    switch_task, status = nbi(
        "POST", f"/devices/{quote(device_id, safe='')}/tasks",
        params={"connection_request": ""},
        body={"name": "setParameterValues", "parameterValues": [[path, requested, "xsd:string"]]},
    )
    audit("Zugangsart geändert", device_id, f"{current or 'unbekannt'} -> {requested}")
    app.logger.warning("user=%s device=%s access_mode=%s->%s", session.get("user"), device_id, current, requested)
    return jsonify(credentialsTask=credentials_task, switchTask=switch_task, previous=current, requested=requested), status


@app.get("/api/provisions")
@logged_in
def provisions_list():
    provisions, _ = nbi("GET", "/provisions/")
    presets, _ = nbi("GET", "/presets/")
    usage = {}
    for preset in presets:
        for configuration in preset.get("configurations", []):
            if configuration.get("type") == "provision":
                usage.setdefault(configuration.get("name"), []).append(preset.get("_id"))
    for provision in provisions:
        provision["usedBy"] = usage.get(provision.get("_id"), [])
    return jsonify(provisions)


@app.get("/api/provisions/<name>")
@logged_in
def provision_get(name):
    wanted = resource_name(name, "Provision")
    provisions, _ = nbi("GET", "/provisions/")
    provision = next((item for item in provisions if item.get("_id") == wanted), None)
    if provision is None:
        return jsonify(error="Provision nicht gefunden"), 404
    return jsonify(provision)


@app.put("/api/provisions/<name>")
@logged_in
@require_roles("admin")
def provision_put(name):
    wanted = resource_name(name, "Provision")
    script = (request.get_json(silent=True) or {}).get("script")
    if not isinstance(script, str) or not script.strip():
        return jsonify(error="Das Provision-Skript darf nicht leer sein"), 400
    _, status = nbi_raw("PUT", "/provisions/" + quote(wanted, safe=""), data=script,
                        content_type="application/javascript; charset=utf-8")
    audit("Provision gespeichert", wanted, f"{len(script)} Zeichen")
    return jsonify(ok=True, name=wanted), status


@app.delete("/api/provisions/<name>")
@logged_in
@require_roles("admin")
def provision_delete(name):
    wanted = resource_name(name, "Provision")
    presets, _ = nbi("GET", "/presets/")
    references = [preset.get("_id") for preset in presets for configuration in preset.get("configurations", [])
                  if configuration.get("type") == "provision" and configuration.get("name") == wanted]
    if references:
        return jsonify(error="Provision wird noch von Presets verwendet", presets=references), 409
    nbi_raw("DELETE", "/provisions/" + quote(wanted, safe=""))
    audit("Provision gelöscht", wanted)
    return jsonify(ok=True)


@app.get("/api/presets")
@logged_in
def presets_list():
    return jsonify(nbi("GET", "/presets/")[0])


@app.get("/api/presets/<name>")
@logged_in
def preset_get(name):
    wanted = resource_name(name, "Preset")
    presets, _ = nbi("GET", "/presets/")
    preset = next((item for item in presets if item.get("_id") == wanted), None)
    if preset is None:
        return jsonify(error="Preset nicht gefunden"), 404
    return jsonify(preset)


@app.put("/api/presets/<name>")
@logged_in
@require_roles("admin")
def preset_put(name):
    wanted = resource_name(name, "Preset")
    preset = request.get_json(silent=True)
    if not isinstance(preset, dict):
        return jsonify(error="Preset muss ein JSON-Objekt sein"), 400
    preset.pop("_id", None)
    configurations = preset.get("configurations", [])
    if not isinstance(configurations, list):
        return jsonify(error="configurations muss eine Liste sein"), 400
    available = {item.get("_id") for item in nbi("GET", "/provisions/")[0]}
    missing = sorted({item.get("name") for item in configurations
                      if item.get("type") == "provision" and item.get("name") not in available})
    if missing:
        return jsonify(error="Unbekannte Provision(en): " + ", ".join(missing)), 400
    payload, status = nbi("PUT", "/presets/" + quote(wanted, safe=""), body=preset)
    audit("Preset gespeichert", wanted, f"{len(configurations)} Konfigurationen")
    return jsonify(payload), status


@app.delete("/api/presets/<name>")
@logged_in
@require_roles("admin")
def preset_delete(name):
    wanted = resource_name(name, "Preset")
    payload, status = nbi("DELETE", "/presets/" + quote(wanted, safe=""))
    audit("Preset gelöscht", wanted)
    return jsonify(payload), status


@app.post("/api/provisions/execute")
@logged_in
@require_roles("admin", "operator")
def provision_execute():
    data = request.get_json(silent=True) or {}
    device_id = str(data.get("deviceId", "")).strip()
    name = resource_name(data.get("name"), "Provision")
    args = data.get("args", [])
    if not device_id:
        return jsonify(error="Gerät fehlt"), 400
    if not isinstance(args, list):
        return jsonify(error="Argumente müssen eine JSON-Liste sein"), 400
    available = {item.get("_id") for item in nbi("GET", "/provisions/")[0]}
    if name not in available:
        return jsonify(error="Provision nicht gefunden"), 404
    task = {"name": "provisions", "provisions": [[name, *args]]}
    params = {"connection_request": ""} if data.get("connectionRequest", True) else None
    payload, status = nbi("POST", f"/devices/{quote(device_id, safe='')}/tasks", params=params, body=task)
    audit("Provision einmalig ausgeführt", device_id, f"{name} ({len(args)} Argumente)")
    return jsonify(payload), status


@app.get("/api/tasks")
@logged_in
def tasks():
    task_list = nbi("GET", "/tasks")[0]
    fault_list = nbi("GET", "/faults")[0]
    faults_by_channel = {fault.get("channel"): fault for fault in fault_list}
    for task in task_list:
        fault = faults_by_channel.get("task_" + str(task.get("_id", "")))
        if fault:
            task["fault"] = {
                "id": fault.get("_id"),
                "code": fault.get("code"),
                "message": fault.get("message"),
                "detail": fault.get("detail"),
                "retries": fault.get("retries", 0),
                "timestamp": fault.get("timestamp"),
            }
    return jsonify(task_list)


@app.delete("/api/tasks/<task_id>")
@logged_in
@require_roles("admin", "operator")
def delete_task(task_id):
    payload = nbi("DELETE", "/tasks/" + quote(task_id, safe=""))[0]
    audit("Auftrag entfernt", task_id)
    return jsonify(payload)


@app.get("/api/crm/settings")
@logged_in
@require_roles("admin")
def crm_settings_get():
    return jsonify(
        url=setting("crm_url", ""),
        entity=setting("crm_entity", "Account"),
        numberField=setting("crm_number_field", "cCustomerNumber"),
        nameField=setting("crm_name_field", "name"),
        apiKeyConfigured=bool(setting("crm_api_key")),
    )


@app.get("/api/acs/settings")
@logged_in
@require_roles("admin")
def acs_settings_get():
    return jsonify(url=setting("acs_nbi_url", ACS_DEFAULT))


USP_TEMPLATE_DEFAULTS = {
    "endpoint": "usp:noisens:controller",
    "host": "usp.noisens.de",
    "port": 8883,
    "transport": "mqtt",
    "username": "",
    "provisioningCode": "",
    "clientCertificate": "None",
    "controllerTopic": "usp/controller",
    "responseTopic": "usp/agent/[[EID]]",
    "clientIdTemplate": "fritzbox-[[SERIAL]]",
    "path": "/usp",
    "enabled": True,
    "rights": {name: True for name in ("WiFi", "Controller", "Mesh", "Internet", "System", "VoIP")},
}


def usp_template():
    raw = setting("usp_controller_template", "")
    if not raw:
        return {**USP_TEMPLATE_DEFAULTS, "rights": dict(USP_TEMPLATE_DEFAULTS["rights"])}
    try:
        stored = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        stored = {}
    template = {**USP_TEMPLATE_DEFAULTS, **stored}
    template["rights"] = {**USP_TEMPLATE_DEFAULTS["rights"], **stored.get("rights", {})}
    return template


def validated_usp_template(data, previous=None):
    previous = previous or {}
    transport = str(data.get("transport", "mqtt")).strip().lower()
    if transport not in {"mqtt", "websocket"}:
        raise ValueError("USP-Transport muss MQTT oder WebSocket sein")
    endpoint = str(data.get("endpoint", "")).strip()
    host = str(data.get("host", "")).strip()
    if not endpoint or len(endpoint) > 64:
        raise ValueError("Endpoint-ID fehlt oder ist zu lang")
    if not host or len(host) > 255 or "://" in host:
        raise ValueError("Host muss als FQDN oder IP-Adresse ohne Protokoll angegeben werden")
    try:
        port = int(data.get("port", 8883 if transport == "mqtt" else 443))
    except (TypeError, ValueError):
        raise ValueError("Ungültiger USP-Port")
    if not 1 <= port <= 65535:
        raise ValueError("USP-Port muss zwischen 1 und 65535 liegen")
    certificate = str(data.get("clientCertificate", "None"))
    if certificate not in {"None", "DeviceCert", "TR069Cert", "Other"}:
        raise ValueError("Ungültiges Client-Zertifikat")
    password = str(data.get("password", "")) or str(previous.get("password", ""))
    return {
        "endpoint": endpoint,
        "host": host,
        "port": port,
        "transport": transport,
        "username": str(data.get("username", "")).strip(),
        "password": password,
        "provisioningCode": str(data.get("provisioningCode", "")).strip(),
        "clientCertificate": certificate,
        "controllerTopic": str(data.get("controllerTopic", "")).strip(),
        "responseTopic": str(data.get("responseTopic", "")).strip(),
        "clientIdTemplate": str(data.get("clientIdTemplate", "")).strip(),
        "path": str(data.get("path", "/usp")).strip(),
        "enabled": bool(data.get("enabled", True)),
        "rights": {name: bool((data.get("rights") or {}).get(name, False))
                   for name in ("WiFi", "Controller", "Mesh", "Internet", "System", "VoIP")},
    }


@app.get("/api/usp/template")
@logged_in
@require_roles("admin")
def usp_template_get():
    template = usp_template()
    public = {key: value for key, value in template.items() if key != "password"}
    public["passwordConfigured"] = bool(template.get("password"))
    public["configured"] = bool(setting("usp_controller_template", ""))
    return jsonify(public)


@app.put("/api/usp/template")
@logged_in
@require_roles("admin")
def usp_template_put():
    data = request.get_json(silent=True) or {}
    try:
        template = validated_usp_template(data, usp_template())
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    if template["transport"] == "mqtt" and not template["controllerTopic"]:
        return jsonify(error="MQTT-Controller-Topic fehlt"), 400
    if not template["password"]:
        return jsonify(error="Kennwort für den USP-Controller fehlt"), 400
    save_setting("usp_controller_template", json.dumps(template, separators=(",", ":")), encrypted=True)
    audit("usp.template.update", template["endpoint"], f"{template['transport']} {template['host']}:{template['port']}")
    return jsonify(ok=True, configured=True, passwordConfigured=True)


@app.post("/api/device/usp/template")
@logged_in
@require_roles("admin")
def usp_template_apply():
    data = request.get_json(silent=True) or {}
    device_id = str(data.get("deviceId", "")).strip()
    if not device_id:
        return jsonify(error="Geräte-ID fehlt"), 400
    if not setting("usp_controller_template", ""):
        return jsonify(error="Unter Konfiguration ist noch kein USP-Standardcontroller gespeichert"), 400
    template = usp_template()
    query = json.dumps({"_id": device_id}, separators=(",", ":"))
    devices, _ = nbi("GET", "/devices", params={"query": query})
    if not devices:
        return jsonify(error="Gerät nicht gefunden"), 404
    device_data = devices[0]
    management = device_data.get("InternetGatewayDevice", {}).get("ManagementServer", {})
    allowed = parameter_value(device_data, "InternetGatewayDevice.ManagementServer.X_AVM-DE_USPControllerAddAllowed")
    if allowed is not True:
        return jsonify(error="Die FRITZ!Box erlaubt das Hinzufügen eines USP-Controllers derzeit nicht"), 409
    controllers = management.get("X_AVM-DE_USPController", {})
    for key, controller in controllers.items():
        if key.startswith("_") or not isinstance(controller, dict):
            continue
        if parameter_value(controller, "EndpointID") == template["endpoint"]:
            return jsonify(error="Dieser USP-Standardcontroller ist auf dem Gerät bereits vorhanden"), 409
    serial = str(parameter_value(device_data, "InternetGatewayDevice.DeviceInfo.SerialNumber", device_id.rsplit("-", 1)[-1]))
    client_id = template["clientIdTemplate"].replace("[[SERIAL]]", serial).replace("[[DEVICE_ID]]", device_id)
    values = [
        ["Enable", template["enabled"], "xsd:boolean"], ["UseTLS", True, "xsd:boolean"],
        ["EndpointID", template["endpoint"], "xsd:string"], ["Host", template["host"], "xsd:string"],
        ["Username", template["username"], "xsd:string"], ["Password", template["password"], "xsd:string"],
        ["Port", template["port"], "xsd:unsignedInt"], ["MTP", template["transport"], "xsd:string"],
        ["ProvisioningCode", template["provisioningCode"], "xsd:string"],
        ["ClientCertificate", template["clientCertificate"], "xsd:string"],
    ]
    if template["transport"] == "mqtt":
        values.extend([["MQTTControllerTopic", template["controllerTopic"], "xsd:string"],
                       ["MQTTResponseTopic", template["responseTopic"], "xsd:string"],
                       ["MQTTClientID", client_id, "xsd:string"]])
    else:
        values.append(["Path", template["path"], "xsd:string"])
    values.extend([[f"AccessRights.{name}", enabled, "xsd:boolean"]
                   for name, enabled in template["rights"].items()])
    encoded = quote(device_id, safe="")
    task, status = nbi("POST", f"/devices/{encoded}/tasks", params={"connection_request": ""},
                       body={"name": "addObject", "objectName": "InternetGatewayDevice.ManagementServer.X_AVM-DE_USPController",
                             "parameterValues": values})
    audit("usp.template.apply", device_id, template["endpoint"])
    return jsonify(ok=True, task=task), status


CUSTOM_LOGO_PATH = "/data/custom-company-logo"


@app.get("/api/branding")
def branding_get():
    custom = os.path.isfile(CUSTOM_LOGO_PATH) and bool(setting("brand_logo_content_type"))
    return jsonify(
        customLogo=custom,
        companyName=setting("brand_company_name", "NoiSens Services"),
        logoUrl="/api/branding/logo" if custom else "/static/branding/noisens-logo.png",
    )


@app.get("/api/branding/logo")
def branding_logo():
    content_type = setting("brand_logo_content_type")
    if not content_type or not os.path.isfile(CUSTOM_LOGO_PATH):
        return send_file("static/branding/noisens-logo.png", mimetype="image/png", max_age=3600)
    return send_file(CUSTOM_LOGO_PATH, mimetype=content_type, max_age=0)


@app.post("/api/branding/logo")
@logged_in
@require_roles("admin")
def branding_logo_upload():
    upload = request.files.get("logo")
    if not upload or not upload.filename:
        return jsonify(error="Bitte eine Logodatei auswählen"), 400
    data = upload.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        return jsonify(error="Das Logo darf maximal 2 MB groß sein"), 400
    signatures = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
                  (b"RIFF", "image/webp"))
    content_type = next((kind for signature, kind in signatures if data.startswith(signature)), None)
    if content_type == "image/webp" and data[8:12] != b"WEBP":
        content_type = None
    if not content_type:
        return jsonify(error="Erlaubt sind PNG, JPEG oder WebP"), 400
    temporary = CUSTOM_LOGO_PATH + ".new"
    with open(temporary, "wb") as logo_file:
        logo_file.write(data)
    os.replace(temporary, CUSTOM_LOGO_PATH)
    save_setting("brand_logo_content_type", content_type)
    audit("branding.logo.update", upload.filename)
    return jsonify(ok=True, logoUrl="/api/branding/logo")


@app.delete("/api/branding/logo")
@logged_in
@require_roles("admin")
def branding_logo_reset():
    if os.path.isfile(CUSTOM_LOGO_PATH):
        os.remove(CUSTOM_LOGO_PATH)
    save_setting("brand_logo_content_type", "")
    audit("branding.logo.reset", "NoiSens Services")
    return jsonify(ok=True, logoUrl="/static/branding/noisens-logo.png")


@app.put("/api/acs/settings")
@logged_in
@require_roles("admin")
def acs_settings_put():
    data = request.get_json(silent=True) or {}
    url = str(data.get("url", "")).strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        return jsonify(error="ACS-API-URL muss mit http:// oder https:// beginnen"), 400
    try:
        response = requests.get(url + "/devices", params={"limit": 1, "projection": "_id"}, timeout=8)
        if not response.ok:
            raise RuntimeError(f"HTTP {response.status_code}")
    except Exception as exc:
        return jsonify(error=f"GenieACS-API nicht erreichbar: {exc}"), 400
    save_setting("acs_nbi_url", url)
    audit("acs.settings.update", url)
    return jsonify(ok=True, url=url)


@app.post("/api/acs/test")
@logged_in
@require_roles("admin")
def acs_test():
    url = setting("acs_nbi_url", ACS_DEFAULT).rstrip("/")
    response = requests.get(url + "/devices", params={"limit": 1, "projection": "_id"}, timeout=8)
    if not response.ok:
        raise RuntimeError(f"GenieACS antwortet mit HTTP {response.status_code}")
    audit("acs.connection.test", url, "success")
    return jsonify(ok=True, message="Verbindung erfolgreich", version=response.headers.get("GenieACS-Version", ""))


@app.get("/api/acs/status")
@logged_in
def acs_status():
    url = setting("acs_nbi_url", ACS_DEFAULT).rstrip("/")
    started = time.monotonic()
    try:
        response = requests.get(url + "/devices", params={"limit": 1, "projection": "_id"}, timeout=5)
        latency_ms = round((time.monotonic() - started) * 1000)
        if not response.ok:
            return jsonify(ok=False, status="Nicht erreichbar", detail=f"HTTP {response.status_code}", latencyMs=latency_ms)
        return jsonify(
            ok=True,
            status="Verbunden",
            version=response.headers.get("GenieACS-Version", ""),
            latencyMs=latency_ms,
        )
    except requests.RequestException as exc:
        latency_ms = round((time.monotonic() - started) * 1000)
        return jsonify(ok=False, status="Nicht erreichbar", detail=str(exc), latencyMs=latency_ms)


@app.put("/api/crm/settings")
@logged_in
@require_roles("admin")
def crm_settings_put():
    data = request.get_json(silent=True) or {}
    url = str(data.get("url", "")).strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        return jsonify(error="CRM-URL muss mit http:// oder https:// beginnen"), 400
    entity = str(data.get("entity", "Account")).strip()
    number_field = str(data.get("numberField", "cCustomerNumber")).strip()
    name_field = str(data.get("nameField", "name")).strip()
    if not all(x.replace("_", "").isalnum() for x in (entity, number_field, name_field)):
        return jsonify(error="Ungültiger Objekt- oder Feldname"), 400
    save_setting("crm_url", url)
    save_setting("crm_entity", entity)
    save_setting("crm_number_field", number_field)
    save_setting("crm_name_field", name_field)
    api_key = str(data.get("apiKey", "")).strip()
    if api_key:
        save_setting("crm_api_key", api_key, encrypted=True)
    CRM_CACHE.clear()
    audit("crm.settings.update", url, f"entity={entity}, numberField={number_field}, nameField={name_field}")
    return jsonify(ok=True, apiKeyConfigured=bool(setting("crm_api_key")))


@app.post("/api/crm/test")
@logged_in
@require_roles("admin")
def crm_test():
    payload = crm_request(setting("crm_entity", "Account"), params={"maxSize": 1, "select": "id"})
    audit("crm.connection.test", setting("crm_url"), "success")
    return jsonify(ok=True, message="Verbindung erfolgreich", records=payload.get("total"))


@app.get("/api/crm/customer")
@logged_in
def crm_customer_get():
    number = request.args.get("number", "").strip()
    if not number:
        return jsonify(error="Kundennummer fehlt"), 400
    return jsonify(crm_customer(number))


@app.get("/api/network/provider")
@logged_in
def network_provider_get():
    address = request.args.get("ip", "").strip()
    if not address:
        return jsonify(error="IP-Adresse fehlt"), 400
    try:
        result = ripe_provider(address)
    except ValueError:
        return jsonify(error="Ungültige IP-Adresse"), 400
    except requests.RequestException as exc:
        app.logger.warning("RIPEstat lookup failed for %s: %s", address, exc)
        return jsonify(error="Providerabfrage bei RIPEstat derzeit nicht verfügbar"), 502
    return jsonify(result)


@app.post("/api/tasks/<task_id>/retry")
@logged_in
@require_roles("admin", "operator")
def retry_task(task_id):
    payload = nbi("POST", "/tasks/" + quote(task_id, safe="") + "/retry")[0]
    audit("Auftrag wiederholt", task_id)
    return jsonify(payload)


@app.get("/api/faults")
@logged_in
def faults():
    return jsonify(nbi("GET", "/faults")[0])


@app.delete("/api/faults")
@logged_in
@require_roles("admin", "operator")
def delete_fault():
    fault_id = request.args.get("id", "")
    payload = nbi("DELETE", "/faults/" + quote(fault_id, safe=""))[0]
    audit("Fehler quittiert", fault_id)
    return jsonify(payload)


@app.get("/api/files")
@logged_in
def files_list():
    return jsonify(nbi("GET", "/files")[0])


@app.post("/api/files")
@logged_in
@require_roles("admin")
def upload_file():
    upload = request.files.get("file")
    if not upload:
        return jsonify(error="Datei fehlt"), 400
    metadata = {
        "fileType": request.form.get("fileType", "1 Firmware Upgrade Image"),
        "oui": request.form.get("oui", ""),
        "productClass": request.form.get("productClass", ""),
        "version": request.form.get("version", ""),
    }
    headers = {"metadata": json.dumps(metadata)}
    response = requests.put(setting("acs_nbi_url", ACS_DEFAULT).rstrip("/") + "/files/" + quote(upload.filename, safe=""), data=upload.stream, headers=headers, timeout=300)
    if not response.ok:
        raise RuntimeError(f"GenieACS {response.status_code}: {response.text}")
    audit("Datei hochgeladen", upload.filename, metadata.get("fileType", ""))
    return jsonify(ok=True)


@app.delete("/api/files")
@logged_in
@require_roles("admin")
def delete_file():
    name = request.args.get("name", "")
    payload = nbi("DELETE", "/files/" + quote(name, safe=""))[0]
    audit("Datei gelöscht", name)
    return jsonify(payload)


@app.post("/api/expert")
@logged_in
@require_roles("admin")
def expert():
    data = request.get_json(silent=True) or {}
    method = str(data.get("method", "GET")).upper()
    if method not in {"GET", "POST", "PUT", "DELETE"}:
        return jsonify(error="Methode nicht erlaubt"), 400
    path = str(data.get("path", "/devices"))
    body = data.get("body")
    payload, status = nbi(method, path, body=body)
    audit("Expertenmodus", f"{method} {path}")
    app.logger.warning("user=%s expert=%s %s", session.get("user"), method, path)
    return jsonify(status=status, data=payload)


@app.get("/health")
def health():
    try:
        nbi("GET", "/devices", params={"limit": "1", "projection": "_id"}, timeout=5)
        return jsonify(status="ok")
    except Exception as exc:
        return jsonify(status="degraded", error=str(exc)), 503


def traffic_sampler_loop():
    while True:
        try:
            with app.app_context():
                traffic_history.__wrapped__()
        except Exception:
            app.logger.exception("background traffic sample failed")
        time.sleep(300)


if os.getenv("ENABLE_TRAFFIC_SAMPLER", "false").lower() == "true":
    threading.Thread(target=traffic_sampler_loop, name="traffic-sampler", daemon=True).start()
