#!/usr/bin/env python3
"""Public iTorah push ingress, APNs Shortcut Bridge relay, OAuth 2.0 PKCE, and Remote MCP."""
import argparse, base64, contextlib, datetime, hashlib, hmac, html, json, os, plistlib, re, secrets, sqlite3, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

DB = Path(os.environ.get("ITORAH_PAIRING_DB", "/mnt/development/services/itorah-push/data/pairing.sqlite3"))
BACKEND = os.environ.get("ITORAH_BACKEND", "http://127.0.0.1:38260").rstrip("/")
DELIVERY = os.environ.get("ITORAH_DELIVERY_READY", "0") == "1"
PUBLIC_URL = os.environ.get("ITORAH_PUBLIC_URL", "https://torah-social.tail0a6c7d.ts.net:10000/itorah-push").rstrip("/")
PREFIX = "/itorah-push"
TTL = 900
AUTO_ENROLL = os.environ.get("ITORAH_AUTO_ENROLL", "0") == "1"
ATTEST_VERSIONS = frozenset(filter(None, os.environ.get("ITORAH_ATTEST_VERSIONS", "").split(",")))
ATTEST_LIMIT = 32
ATTEST_TTL = 300
MAX_BODY = 8192
MAX_CONTROL_BODY = 65536
MAX_RESULT_BODY = 16 * 1024 * 1024
HEX = re.compile(r"^[a-f0-9]{64}$")
TOKEN = re.compile(r"^[a-fA-F0-9]{32,160}$")
PUSH_FIELDS = {"title", "subtitle", "body", "group", "sound", "level", "ttl", "id"}
SLOTS = threading.BoundedSemaphore(24)

BRIDGE_LOCK = threading.Lock()
BRIDGE_WAITERS: dict[str, threading.Event] = {}


def connect():
    os.umask(0o077)
    DB.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    c = sqlite3.connect(DB, timeout=10, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("""CREATE TABLE IF NOT EXISTS devices(
        installation TEXT PRIMARY KEY, code TEXT UNIQUE, expires INTEGER,
        approved INTEGER NOT NULL DEFAULT 0, push_key TEXT UNIQUE,
        last_seen INTEGER NOT NULL, last_push INTEGER NOT NULL DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS bridge_requests(
        request_id TEXT PRIMARY KEY, device_key TEXT NOT NULL, action TEXT NOT NULL,
        shortcut_name TEXT, status TEXT NOT NULL, created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL, result_text TEXT, result_json TEXT,
        parsed_summary_json TEXT, error TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS shortcuts_cache(
        cache_key TEXT PRIMARY KEY, device_key TEXT NOT NULL, name TEXT NOT NULL,
        source_format TEXT NOT NULL, action_count INTEGER NOT NULL,
        actions_json TEXT NOT NULL, raw_plist_json TEXT, note TEXT,
        raw_sha256 TEXT, updated_at INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS mcp_pair_codes(
        code TEXT PRIMARY KEY, device_key TEXT NOT NULL,
        expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS oauth_clients(
        client_id TEXT PRIMARY KEY, redirect_uris_json TEXT NOT NULL,
        client_name TEXT, created_at INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS oauth_codes(
        code TEXT PRIMARY KEY, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL,
        code_challenge TEXT NOT NULL, code_challenge_method TEXT NOT NULL,
        scope TEXT NOT NULL, device_key TEXT NOT NULL, expires INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS oauth_tokens(
        token_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL,
        device_key TEXT NOT NULL, scope TEXT NOT NULL,
        expires INTEGER NOT NULL, kind TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS attest_keys(
        installation TEXT PRIMARY KEY, key_id TEXT UNIQUE NOT NULL,
        public_key BLOB NOT NULL, receipt BLOB NOT NULL,
        counter INTEGER NOT NULL, token_hash TEXT UNIQUE NOT NULL,
        version TEXT NOT NULL, created INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','active','revoked')))""")
    c.execute("""CREATE TABLE IF NOT EXISTS attest_retired_keys(
        key_id TEXT PRIMARY KEY, installation TEXT NOT NULL, retired INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS attest_challenges(
        installation TEXT PRIMARY KEY, challenge TEXT UNIQUE NOT NULL,
        key_id TEXT NOT NULL, token_hash TEXT NOT NULL,
        mode TEXT NOT NULL, previous_key_id TEXT, created INTEGER NOT NULL, expires INTEGER NOT NULL)""")
    return c


def now():
    return int(time.time())


def hash_secret(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def hash_token(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def backend(path, obj=None):
    request = Request(
        BACKEND + path,
        data=None if obj is None else json.dumps(obj).encode(),
        headers={"Content-Type": "application/json"},
        method="GET" if obj is None else "POST",
    )
    try:
        with urlopen(request, timeout=8) as r:
            return r.status, r.read(65536)
    except HTTPError as e:
        return e.code, b""
    except OSError:
        return 503, b""


def register(obj):
    secret = obj.get("installation_secret", "")
    token = obj.get("devicetoken", "")
    if not isinstance(secret, str) or not HEX.fullmatch(secret) or not isinstance(token, str) or not TOKEN.fullmatch(token):
        return 400, {"code": 400, "message": "Invalid registration"}
    identity = hash_secret(secret)
    t = now()
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM attest_keys WHERE installation=?", (identity,)).fetchone():
            c.execute("ROLLBACK")
            return 403, {"code": 403, "message": "App Attest registration required"}
        c.execute("DELETE FROM devices WHERE approved=0 AND expires<=?", (t,))
        row = c.execute("SELECT code,expires,approved,push_key FROM devices WHERE installation=?", (identity,)).fetchone()
        if not row:
            if c.execute("SELECT count(*) FROM devices WHERE approved=0").fetchone()[0] >= 64:
                c.execute("COMMIT")
                return 429, {"code": 429, "message": "Pairing capacity reached; try later"}
            while True:
                code = f"{secrets.randbelow(100000000):08d}"
                if not c.execute("SELECT 1 FROM devices WHERE code=?", (code,)).fetchone():
                    break
            c.execute(
                "INSERT INTO devices(installation,code,expires,last_seen) VALUES(?,?,?,?)",
                (identity, code, t + TTL, t),
            )
            c.execute("COMMIT")
            return 202, {"code": 202, "data": {"state": "pending", "pairing_code": code, "expires_in": TTL}}
        code, expiry, approved, key = row
        if not approved:
            c.execute("COMMIT")
            return 202, {"code": 202, "data": {"state": "pending", "pairing_code": code, "expires_in": max(0, expiry - t)}}
        c.execute("UPDATE devices SET last_seen=? WHERE installation=?", (t, identity))
        c.execute("COMMIT")
    status, raw = backend("/register", {"device_key": key, "device_token": token.lower(), "device_type": "ios"})
    if status != 200:
        return 503, {"code": 503, "message": "Registration backend unavailable"}
    try:
        response = json.loads(raw)
        if response.get("code") != 200 or response.get("data", {}).get("device_key") != key:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        return 503, {"code": 503, "message": "Registration backend unavailable"}
    return 200, {"code": 200, "data": {"state": "paired", "key": key}}


def attest_error(code, message):
    return code, {"code": code, "message": message}


def attest_fields(obj):
    from app_attest import b64, need
    secret = obj.get("installation_secret")
    token = obj.get("devicetoken")
    kid = obj.get("key_id")
    need(isinstance(secret, str) and HEX.fullmatch(secret))
    need(isinstance(token, str) and TOKEN.fullmatch(token))
    key_id = b64(kid, 32)
    need(len(key_id) == 32)
    return secret, token.lower(), kid, key_id


def attest_challenge(obj):
    if not AUTO_ENROLL or not ATTEST_VERSIONS:
        return attest_error(503, "Automatic registration not enabled")
    try:
        secret, token, kid, _ = attest_fields(obj)
    except (ValueError, TypeError):
        return attest_error(400, "Invalid registration")
    identity, token_hash, t = hash_secret(secret), hash_token(token), now()
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM attest_challenges WHERE expires<=?", (t,))
        prior = c.execute("SELECT key_id,state FROM attest_keys WHERE installation=?", (identity,)).fetchone()
        previous_key_id = None
        if c.execute("SELECT 1 FROM attest_retired_keys WHERE key_id=?", (kid,)).fetchone():
            c.execute("ROLLBACK")
            return attest_error(403, "Installation not authorized")
        if prior:
            device = c.execute("SELECT approved,push_key FROM devices WHERE installation=?", (identity,)).fetchone()
            if prior[1] == "revoked" or not device:
                c.execute("ROLLBACK")
                return attest_error(403, "Installation not authorized")
            if prior[0] == kid:
                mode = "assert"
            else:
                # Reinstallation invalidates the device-bound App Attest key.
                # Recovery requires the original high-entropy installation
                # credential plus the original device capability for an active
                # installation, and fresh genuine TestFlight attestation.
                recovery = obj.get("recovery_key")
                if device[0] and (not isinstance(recovery, str) or not HEX.fullmatch(recovery)
                                  or not hmac.compare_digest(recovery, device[1])):
                    c.execute("ROLLBACK")
                    return attest_error(403, "Installation not authorized")
                if c.execute("SELECT 1 FROM attest_keys WHERE key_id=?", (kid,)).fetchone():
                    c.execute("ROLLBACK")
                    return attest_error(403, "Installation not authorized")
                mode = "rotate"
                previous_key_id = prior[0]
        else:
            if c.execute("SELECT 1 FROM attest_keys WHERE key_id=?", (kid,)).fetchone():
                c.execute("ROLLBACK")
                return attest_error(403, "Installation not authorized")
            if c.execute("SELECT count(*) FROM attest_keys").fetchone()[0] >= ATTEST_LIMIT:
                c.execute("ROLLBACK")
                return attest_error(429, "Enrollment capacity reached")
            mode = "attest"
        previous = c.execute("SELECT created FROM attest_challenges WHERE installation=?", (identity,)).fetchone()
        if previous and t - previous[0] < 2:
            c.execute("ROLLBACK")
            return attest_error(429, "Try again shortly")
        if mode == "attest" and not previous and c.execute("SELECT count(*) FROM attest_challenges WHERE mode='attest'").fetchone()[0] >= 256:
            c.execute("ROLLBACK")
            return attest_error(429, "Registration capacity reached")
        challenge = secrets.token_hex(32)
        c.execute("INSERT OR REPLACE INTO attest_challenges VALUES(?,?,?,?,?,?,?,?)",
                  (identity, challenge, kid, token_hash, mode, previous_key_id, t, t + ATTEST_TTL))
        c.execute("COMMIT")
    return 200, {"code": 200, "data": {"challenge": challenge, "mode": mode, "expires_in": ATTEST_TTL}}


def attest_register(obj):
    if not AUTO_ENROLL or not ATTEST_VERSIONS:
        return attest_error(503, "Automatic registration not enabled")
    from app_attest import b64, verify_attestation, verify_assertion
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.x509 import ExtensionNotFound
    import subprocess
    from OpenSSL.crypto import X509StoreContextError, Error as OpenSSLError
    import cbor2
    try:
        secret, token, kid, key_id = attest_fields(obj)
        challenge = obj.get("challenge")
        if not isinstance(challenge, str) or not HEX.fullmatch(challenge):
            raise ValueError()
        proof = b64(obj.get("proof"), 40000)
    except (ValueError, TypeError):
        return attest_error(400, "Invalid registration")
    identity, token_hash, t = hash_secret(secret), hash_token(token), now()
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT challenge,key_id,token_hash,mode,expires,previous_key_id FROM attest_challenges WHERE installation=?", (identity,)).fetchone()
        if not row or row[:3] != (challenge, kid, token_hash) or row[4] <= t:
            c.execute("ROLLBACK")
            return attest_error(403, "Invalid or expired challenge")
        mode, previous_key_id = row[3], row[5]
        # Consume before expensive verification, even on invalid proof; never replay.
        c.execute("DELETE FROM attest_challenges WHERE installation=?", (identity,))
        prior = c.execute("SELECT key_id,public_key,counter FROM attest_keys WHERE installation=?", (identity,)).fetchone()
        c.execute("COMMIT")
    client_data = "\n".join(("itorah-registration-v2", mode, challenge, secret, token, kid)).encode("ascii")
    try:
        if (mode == "attest" and prior is None) or (mode == "rotate" and prior and prior[0] == previous_key_id):
            public_key, receipt, version = verify_attestation(proof, key_id, client_data, ATTEST_VERSIONS)
            counter = 0
        elif mode == "assert" and prior and prior[0] == kid:
            counter, version = verify_assertion(proof, prior[1], client_data, prior[2], ATTEST_VERSIONS)
        else:
            return attest_error(403, "Installation not authorized")
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError, InvalidSignature,
            X509StoreContextError, OpenSSLError, cbor2.CBORDecodeError, ExtensionNotFound, UnsupportedAlgorithm):
        return attest_error(403, "Invalid App Attest evidence")
    except (OSError, TimeoutError, subprocess.TimeoutExpired):
        return attest_error(503, "App Attest verification unavailable")
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        current = c.execute("SELECT key_id,counter,state FROM attest_keys WHERE installation=?", (identity,)).fetchone()
        device = c.execute("SELECT approved,push_key FROM devices WHERE installation=?", (identity,)).fetchone()
        conflict = c.execute("SELECT 1 FROM attest_keys WHERE (key_id=? OR token_hash=?) AND installation<>?", (kid, token_hash, identity)).fetchone()
        retired = c.execute("SELECT 1 FROM attest_retired_keys WHERE key_id=?", (kid,)).fetchone()
        if conflict or retired or (mode == "assert" and (not current or current[0] != kid or counter <= current[1] or current[2] == "revoked" or not device)) or (mode == "attest" and current) or (mode == "rotate" and (not current or current[0] != previous_key_id or current[2] == "revoked" or not device)):
            c.execute("ROLLBACK")
            return attest_error(403, "Installation not authorized")
        if mode == "attest" and c.execute("SELECT count(*) FROM attest_keys").fetchone()[0] >= ATTEST_LIMIT:
            c.execute("ROLLBACK")
            return attest_error(429, "Enrollment capacity reached")
        # Persist verified identity before asking the backend. A failed APNs
        # mapping must be retryable using assertions, not a new attestation.
        # Existing approved legacy installations keep their capability.
        key = device[1] if device and device[1] else secrets.token_hex(32)
        if mode == "attest":
            c.execute("""INSERT INTO devices(installation,approved,push_key,last_seen)
                VALUES(?,0,?,?) ON CONFLICT(installation) DO UPDATE SET
                push_key=excluded.push_key,last_seen=excluded.last_seen,code=NULL,expires=NULL""",
                      (identity, key, t))
            c.execute("INSERT INTO attest_keys VALUES(?,?,?,?,?,?,?,?,?)",
                      (identity, kid, public_key, receipt, counter, token_hash, version, t, "pending"))
        elif mode == "rotate":
            c.execute("INSERT INTO attest_retired_keys VALUES(?,?,?)", (previous_key_id, identity, t))
            c.execute("UPDATE attest_keys SET key_id=?,public_key=?,receipt=?,counter=0,token_hash=?,version=?,state='pending' WHERE installation=?",
                      (kid, public_key, receipt, token_hash, version, identity))
        else:
            c.execute("UPDATE attest_keys SET counter=?, token_hash=?,version=? WHERE installation=?",
                      (counter, token_hash, version, identity))
        # Keep verification, token mapping and approval serialized. Pending
        # entries cannot use push/MCP. The proof and counter remain consumed
        # even if the native backend is temporarily unavailable.
        status, raw = backend("/register", {"device_key": key, "device_token": token, "device_type": "ios"})
        try:
            if status != 200 or json.loads(raw).get("code") != 200 or json.loads(raw).get("data", {}).get("device_key") != key:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            c.execute("COMMIT")
            return attest_error(503, "Registration backend unavailable")
        c.execute("UPDATE devices SET approved=1,last_seen=?,code=NULL,expires=NULL WHERE installation=?", (t, identity))
        c.execute("UPDATE attest_keys SET state='active' WHERE installation=?", (identity,))
        c.execute("COMMIT")
    return 200, {"code": 200, "data": {"state": "paired", "key": key}}


def revoke_installation(identity):
    """Local administrator action. Retain the revoked key association so
    that stale proofs cannot reopen the installation."""
    if not isinstance(identity, str) or not HEX.fullmatch(identity):
        raise SystemExit("Expected installation digest")
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT push_key FROM devices WHERE installation=? AND EXISTS(SELECT 1 FROM attest_keys WHERE installation=?)", (identity, identity)).fetchone()
        if not row:
            c.execute("ROLLBACK")
            raise SystemExit("No attested installation matched")
        c.execute("UPDATE attest_keys SET state='revoked' WHERE installation=?", (identity,))
        c.execute("UPDATE devices SET approved=0 WHERE installation=?", (identity,))
        c.execute("DELETE FROM attest_challenges WHERE installation=?", (identity,))
        for table in ("oauth_tokens", "oauth_codes", "mcp_pair_codes"):
            c.execute("DELETE FROM " + table + " WHERE device_key=?", (row[0],))
        c.execute("COMMIT")
    print("Installation revoked; all gateway and OAuth access disabled")


def approve(code):
    if not re.fullmatch(r"[0-9]{8}", code):
        raise SystemExit("Expected an eight-digit code shown on the owner's device")
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT installation FROM devices WHERE code=? AND approved=0 AND expires>?", (code, now())).fetchone()
        if not row:
            c.execute("ROLLBACK")
            raise SystemExit("No live pending request")
        c.execute(
            "UPDATE devices SET approved=1,push_key=?,code=NULL,expires=NULL WHERE installation=?",
            (secrets.token_hex(32), row[0]),
        )
        c.execute("COMMIT")
    print("Pairing approved. Device must refresh registration.")


def mint_mcp_code_for_key(device_key):
    t = now()
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM mcp_pair_codes WHERE expires<=? OR used=1", (t,))
        row = c.execute("SELECT push_key FROM devices WHERE push_key=? AND approved=1", (device_key,)).fetchone()
        if not row:
            c.execute("ROLLBACK")
            return None
        while True:
            code = f"{secrets.randbelow(100000000):08d}"
            if not c.execute("SELECT 1 FROM mcp_pair_codes WHERE code=?", (code,)).fetchone():
                break
        c.execute(
            "INSERT INTO mcp_pair_codes(code,device_key,expires,used) VALUES(?,?,?,0)",
            (code, device_key, t + TTL),
        )
        c.execute("COMMIT")
    return code


def push(obj, *, allow_bridge=False):
    key = obj.get("device_key", "")
    if not isinstance(key, str) or not HEX.fullmatch(key):
        return 401, {"code": 401, "message": "Unauthorized"}
    allowed = PUSH_FIELDS | {"device_key"} | ({"itorah_bridge"} if allow_bridge else set())
    if any(k not in allowed for k in obj):
        return 400, {"code": 400, "message": "Unsupported push field"}
    for k, v in obj.items():
        if k == "device_key":
            continue
        if k == "ttl":
            if type(v) is not int or not 0 <= v <= 86400:
                return 400, {"code": 400, "message": "Invalid ttl"}
        elif not isinstance(v, str) or len(v.encode()) > 3072:
            return 400, {"code": 400, "message": "Invalid push field"}
    if obj.get("level", "active") not in ("active", "passive"):
        return 400, {"code": 400, "message": "Unsupported notification level"}
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT last_push FROM devices WHERE push_key=? AND approved=1", (key,)).fetchone()
        if row is None:
            c.execute("ROLLBACK")
            return 401, {"code": 401, "message": "Unauthorized"}
        if not DELIVERY:
            c.execute("ROLLBACK")
            return 503, {"code": 503, "message": "APNs delivery is not enabled"}
        t = now()
        if t - row[0] < 2:
            c.execute("ROLLBACK")
            return 429, {"code": 429, "message": "Too many requests"}
        c.execute("UPDATE devices SET last_push=? WHERE push_key=?", (t, key))
        c.execute("COMMIT")
    status, raw = backend("/push", obj)
    if status != 200:
        return 502, {"code": 502, "message": "APNs delivery failed"}
    try:
        if json.loads(raw).get("code") != 200:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        return 502, {"code": 502, "message": "APNs delivery failed"}
    return 200, {"code": 200, "message": "Accepted by APNs"}


def json_safe(value, depth=0):
    if depth > 24:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        if len(raw) <= 256:
            return {"_bytes_b64": base64.b64encode(raw).decode("ascii")}
        return {"_bytes_len": len(raw), "_sha256": hashlib.sha256(raw).hexdigest()}
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): json_safe(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v, depth + 1) for v in value]
    return str(value)


def normalize_shortcut_name(filename, fallback="Unnamed Shortcut"):
    stem = Path(filename or fallback).name
    if stem.lower().endswith(".shortcut"):
        stem = stem[:-9]
    elif stem.lower().endswith(".plist"):
        stem = stem[:-6]
    return stem.strip() or fallback


def parse_shortcut_bytes(raw_bytes, filename, default_name=None):
    digest = hashlib.sha256(raw_bytes).hexdigest()
    name = normalize_shortcut_name(filename, fallback=default_name or "Shortcut")
    if raw_bytes.startswith(b"AEA1"):
        return {
            "name": name,
            "source_format": "signed_aea1",
            "action_count": 0,
            "actions": [],
            "raw_plist": None,
            "note": "Signed Apple .shortcut archive (AEA1). Use Get Dictionary from Input inside Shortcuts to extract unsigned JSON/plist actions.",
            "sha256": digest,
        }
    if raw_bytes.startswith(b"bplist") or raw_bytes.lstrip().startswith((b"<?xml", b"<plist")):
        doc = plistlib.loads(raw_bytes)
        safe_doc = json_safe(doc)
        if isinstance(safe_doc, dict):
            actions = safe_doc.get("WFWorkflowActions") or []
            if not isinstance(actions, list):
                actions = []
            fmt = "bplist" if raw_bytes.startswith(b"bplist") else "xml_plist"
            return {
                "name": name,
                "source_format": fmt,
                "action_count": len(actions),
                "actions": actions,
                "raw_plist": safe_doc,
                "note": None,
                "sha256": digest,
            }
    try:
        parsed_json = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(parsed_json, dict):
            actions = parsed_json.get("WFWorkflowActions") or parsed_json.get("actions") or []
            if not isinstance(actions, list):
                actions = []
            return {
                "name": str(parsed_json.get("name") or name),
                "source_format": "json",
                "action_count": len(actions),
                "actions": actions,
                "raw_plist": parsed_json,
                "note": None,
                "sha256": digest,
            }
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    return {
        "name": name,
        "source_format": "unparsed_file",
        "action_count": 0,
        "actions": [],
        "raw_plist": None,
        "note": f"Uploaded {len(raw_bytes)} bytes ({Path(filename).suffix or 'binary'})",
        "sha256": digest,
    }


def upsert_shortcuts(conn, device_key, entries, t):
    for entry in entries:
        name = entry["name"].strip()
        if not name:
            continue
        cache_key = f"{device_key}:{name}"
        existing = conn.execute(
            "SELECT source_format, action_count FROM shortcuts_cache WHERE cache_key=?",
            (cache_key,),
        ).fetchone()
        if (
            existing
            and existing[0] in ("bplist", "xml_plist", "json")
            and entry["source_format"] == "catalog_name_only"
        ):
            conn.execute("UPDATE shortcuts_cache SET updated_at=? WHERE cache_key=?", (t, cache_key))
            continue
        conn.execute(
            """INSERT INTO shortcuts_cache(
                cache_key,device_key,name,source_format,action_count,actions_json,
                raw_plist_json,note,raw_sha256,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(cache_key) DO UPDATE SET
                 source_format=excluded.source_format,
                 action_count=excluded.action_count,
                 actions_json=excluded.actions_json,
                 raw_plist_json=excluded.raw_plist_json,
                 note=excluded.note,
                 raw_sha256=excluded.raw_sha256,
                 updated_at=excluded.updated_at""",
            (
                cache_key,
                device_key,
                name,
                entry["source_format"],
                entry["action_count"],
                json.dumps(entry["actions"], separators=(",", ":")),
                json.dumps(entry["raw_plist"], separators=(",", ":")) if entry["raw_plist"] is not None else None,
                entry["note"],
                entry["sha256"],
                t,
            ),
        )


def handle_bridge_result(obj):
    device_key = obj.get("device_key", "")
    request_id = str(obj.get("request_id") or "").strip()
    status = str(obj.get("status") or "completed").strip()
    if not isinstance(device_key, str) or not HEX.fullmatch(device_key) or not request_id:
        return 400, {"code": 400, "message": "Invalid bridge result"}
    if status not in ("completed", "failed", "acknowledged"):
        return 400, {"code": 400, "message": "Invalid status"}

    text = obj.get("text")
    raw_json_str = obj.get("json")
    error = obj.get("error")
    shortcut_name = obj.get("shortcut_name")
    files = obj.get("files") or []
    entries = []

    if isinstance(files, list):
        for f in files:
            if not isinstance(f, dict):
                continue
            b64 = f.get("data_b64")
            filename = str(f.get("filename") or "Shortcut.shortcut")
            if not isinstance(b64, str) or not b64:
                continue
            try:
                raw_bytes = base64.b64decode(b64, validate=True)
            except (ValueError, TypeError):
                continue
            entries.append(parse_shortcut_bytes(raw_bytes, filename, default_name=shortcut_name))

    if isinstance(raw_json_str, str) and raw_json_str.strip():
        try:
            decoded = json.loads(raw_json_str)
            if isinstance(decoded, dict):
                if "WFWorkflowActions" in decoded or "actions" in decoded:
                    acts = decoded.get("WFWorkflowActions") or decoded.get("actions") or []
                    entries.append(
                        {
                            "name": str(decoded.get("name") or shortcut_name or "Shortcut"),
                            "source_format": "json",
                            "action_count": len(acts) if isinstance(acts, list) else 0,
                            "actions": acts if isinstance(acts, list) else [],
                            "raw_plist": decoded,
                            "note": None,
                            "sha256": hashlib.sha256(raw_json_str.encode()).hexdigest(),
                        }
                    )
                else:
                    for k, v in decoded.items():
                        if isinstance(v, dict):
                            acts = v.get("WFWorkflowActions") or v.get("actions") or []
                            entries.append(
                                {
                                    "name": str(k),
                                    "source_format": "json",
                                    "action_count": len(acts) if isinstance(acts, list) else 0,
                                    "actions": acts if isinstance(acts, list) else [],
                                    "raw_plist": v,
                                    "note": None,
                                    "sha256": hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest(),
                                }
                            )
            elif isinstance(decoded, list):
                for item in decoded:
                    if isinstance(item, str) and item.strip():
                        entries.append(
                            {
                                "name": item.strip(),
                                "source_format": "catalog_name_only",
                                "action_count": 0,
                                "actions": [],
                                "raw_plist": None,
                                "note": "Synced name catalog",
                                "sha256": None,
                            }
                        )
                    elif isinstance(item, dict) and item.get("name"):
                        acts = item.get("WFWorkflowActions") or item.get("actions") or []
                        entries.append(
                            {
                                "name": str(item["name"]),
                                "source_format": "json" if acts else "catalog_name_only",
                                "action_count": len(acts) if isinstance(acts, list) else 0,
                                "actions": acts if isinstance(acts, list) else [],
                                "raw_plist": item if acts else None,
                                "note": None if acts else "Synced metadata",
                                "sha256": hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest(),
                            }
                        )
        except json.JSONDecodeError:
            pass

    if isinstance(text, str) and text.strip() and not entries:
        for line in text.splitlines():
            clean = line.strip()
            if clean:
                entries.append(
                    {
                        "name": clean[:256],
                        "source_format": "catalog_name_only",
                        "action_count": 0,
                        "actions": [],
                        "raw_plist": None,
                        "note": "Synced from text list",
                        "sha256": None,
                    }
                )

    t = now()
    summary = [
        {"name": e["name"], "source_format": e["source_format"], "action_count": e["action_count"], "note": e["note"]}
        for e in entries
    ]
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        dev = c.execute("SELECT 1 FROM devices WHERE push_key=? AND approved=1", (device_key,)).fetchone()
        if not dev:
            c.execute("ROLLBACK")
            return 401, {"code": 401, "message": "Unauthorized"}
        upsert_shortcuts(c, device_key, entries, t)
        existing_req = c.execute("SELECT action,created_at FROM bridge_requests WHERE request_id=?", (request_id,)).fetchone()
        action = existing_req[0] if existing_req else ("direct_sync" if request_id.startswith("manual-sync") else "bridge_result")
        created_at = existing_req[1] if existing_req else t
        c.execute(
            """INSERT INTO bridge_requests(
                request_id,device_key,action,shortcut_name,status,created_at,updated_at,
                result_text,result_json,parsed_summary_json,error)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(request_id) DO UPDATE SET
                 status=excluded.status,
                 updated_at=excluded.updated_at,
                 result_text=excluded.result_text,
                 result_json=excluded.result_json,
                 parsed_summary_json=excluded.parsed_summary_json,
                 error=excluded.error""",
            (
                request_id,
                device_key,
                action,
                shortcut_name,
                status,
                created_at,
                t,
                text[:65536] if isinstance(text, str) else None,
                raw_json_str[:262144] if isinstance(raw_json_str, str) else None,
                json.dumps(summary, separators=(",", ":")),
                str(error)[:4096] if error else None,
            ),
        )
        c.execute("COMMIT")

    with BRIDGE_LOCK:
        ev = BRIDGE_WAITERS.get(request_id)
        if ev:
            ev.set()

    return 200, {"code": 200, "data": {"request_id": request_id, "shortcuts_indexed": len(summary), "items": summary}}


def handle_mcp_code_request(obj):
    device_key = obj.get("device_key", "")
    if not isinstance(device_key, str) or not HEX.fullmatch(device_key):
        return 401, {"code": 401, "message": "Unauthorized"}
    code = mint_mcp_code_for_key(device_key)
    if not code:
        return 401, {"code": 401, "message": "Unauthorized"}
    return 200, {"code": 200, "data": {"mcp_code": code, "expires_in": TTL, "mcp_url": f"{PUBLIC_URL}/mcp"}}


def valid_redirect_uri(uri):
    try:
        u = urlsplit(uri)
    except ValueError:
        return False
    if u.scheme == "https" and bool(u.netloc):
        return True
    if u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def oauth_metadata():
    return {
        "issuer": PUBLIC_URL,
        "authorization_endpoint": f"{PUBLIC_URL}/oauth/authorize",
        "token_endpoint": f"{PUBLIC_URL}/oauth/token",
        "registration_endpoint": f"{PUBLIC_URL}/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
        "scopes_supported": ["mcp:tools"],
    }


def oauth_protected_resource():
    return {
        "resource": f"{PUBLIC_URL}/mcp",
        "authorization_servers": [PUBLIC_URL],
        "bearer_methods_supported": ["header"],
        "scopes_supported": ["mcp:tools"],
    }


def oauth_register_client(obj):
    redirects = obj.get("redirect_uris")
    if not isinstance(redirects, list) or not redirects or len(redirects) > 10:
        return 400, {"error": "invalid_redirect_uri", "error_description": "redirect_uris must be a non-empty list"}
    if not all(isinstance(u, str) and valid_redirect_uri(u) for u in redirects):
        return 400, {"error": "invalid_redirect_uri", "error_description": "Unsupported redirect_uri"}
    client_id = "cid_" + secrets.token_hex(16)
    client_name = str(obj.get("client_name") or "MCP Client")[:128]
    t = now()
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "INSERT INTO oauth_clients(client_id,redirect_uris_json,client_name,created_at) VALUES(?,?,?,?)",
            (client_id, json.dumps(redirects), client_name, t),
        )
        c.execute("COMMIT")
    return 201, {
        "client_id": client_id,
        "client_name": client_name,
        "redirect_uris": redirects,
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }


def validate_authorize_params(params):
    client_id = (params.get("client_id") or [""])[0]
    redirect_uri = (params.get("redirect_uri") or [""])[0]
    response_type = (params.get("response_type") or [""])[0]
    code_challenge = (params.get("code_challenge") or [""])[0]
    method = (params.get("code_challenge_method") or ["S256"])[0]
    scope = (params.get("scope") or ["mcp:tools"])[0]
    state = (params.get("state") or [""])[0]
    if response_type != "code" or method != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", code_challenge):
        return None, "Invalid OAuth PKCE parameters"
    with contextlib.closing(connect()) as c:
        row = c.execute("SELECT redirect_uris_json,client_name FROM oauth_clients WHERE client_id=?", (client_id,)).fetchone()
    if not row:
        return None, "Unknown OAuth client_id"
    allowed = json.loads(row[0])
    if redirect_uri not in allowed:
        return None, "redirect_uri mismatch"
    return {
        "client_id": client_id,
        "client_name": row[1] or client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": code_challenge,
        "code_challenge_method": method,
        "scope": scope,
        "state": state,
    }, None


def render_authorize_html(ctx, error_msg=None):
    err_html = f'<p class="err">{html.escape(error_msg)}</p>' if error_msg else ""
    hidden = "".join(
        f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">'
        for k, v in (
            ("client_id", ctx["client_id"]),
            ("redirect_uri", ctx["redirect_uri"]),
            ("response_type", "code"),
            ("code_challenge", ctx["code_challenge"]),
            ("code_challenge_method", ctx["code_challenge_method"]),
            ("scope", ctx["scope"]),
            ("state", ctx["state"]),
        )
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>iTorah Shortcuts Hub — Connect ChatGPT</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:440px;margin:48px auto;padding:0 16px;color:#111;background:#f7f8fa}}
.card{{background:#fff;border-radius:14px;padding:24px;box-shadow:0 4px 20px rgba(0,0,0,.06)}}
h1{{font-size:20px;margin:0 0 8px}}
p{{font-size:14px;color:#444;line-height:1.5}}
input[type=text]{{width:100%;box-sizing:border-box;font-size:22px;letter-spacing:4px;text-align:center;padding:12px;border:1px solid #ccc;border-radius:10px;margin:12px 0}}
button{{width:100%;padding:12px;border:0;border-radius:10px;background:#0a66ff;color:#fff;font-size:15px;font-weight:600;cursor:pointer}}
.err{{background:#fee;color:#900;padding:10px;border-radius:8px;font-size:13px}}
</style>
</head>
<body>
<div class="card">
<h1>Connect {html.escape(ctx["client_name"])} to iTorah Shortcuts Hub</h1>
<p>Open <strong>iTorah Shortcuts Hub</strong> on your iPad, go to <em>Shortcuts → MCP → Generate ChatGPT Code</em>, and enter the 8-digit pairing code below.</p>
{err_html}
<form method="POST" action="{html.escape(PUBLIC_URL + '/oauth/authorize')}">
{hidden}
<input type="text" name="mcp_code" inputmode="numeric" pattern="[0-9]{{8}}" maxlength="8" placeholder="00000000" required autofocus>
<button type="submit">Authorize MCP Access</button>
</form>
</div>
</body>
</html>""".encode("utf-8")


def append_query(url, params):
    parts = urlsplit(url)
    existing = parse_qs(parts.query, keep_blank_values=True)
    for k, v in params.items():
        if v:
            existing[k] = [v]
    new_query = urlencode(existing, doseq=True)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, ""))


def oauth_exchange_token(params):
    grant_type = (params.get("grant_type") or [""])[0]
    t = now()
    if grant_type == "authorization_code":
        code = (params.get("code") or [""])[0]
        redirect_uri = (params.get("redirect_uri") or [""])[0]
        verifier = (params.get("code_verifier") or [""])[0]
        if not code or not verifier:
            return 400, {"error": "invalid_request"}
        with contextlib.closing(connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT client_id,redirect_uri,code_challenge,scope,device_key,expires FROM oauth_codes WHERE code=?",
                (code,),
            ).fetchone()
            if not row:
                c.execute("ROLLBACK")
                return 400, {"error": "invalid_grant"}
            c.execute("DELETE FROM oauth_codes WHERE code=?", (code,))
            client_id, saved_uri, challenge, scope, device_key, expires = row
            if expires <= t or (redirect_uri and redirect_uri != saved_uri) or not c.execute("SELECT 1 FROM devices WHERE push_key=? AND approved=1", (device_key,)).fetchone():
                c.execute("COMMIT")
                return 400, {"error": "invalid_grant"}
            expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
            if not hmac.compare_digest(expected, challenge):
                c.execute("COMMIT")
                return 400, {"error": "invalid_grant"}
            access = "itok_" + secrets.token_urlsafe(32)
            refresh = "iref_" + secrets.token_urlsafe(32)
            c.execute(
                "INSERT INTO oauth_tokens(token_hash,client_id,device_key,scope,expires,kind) VALUES(?,?,?,?,?,?)",
                (hash_token(access), client_id, device_key, scope, t + 86400, "access"),
            )
            c.execute(
                "INSERT INTO oauth_tokens(token_hash,client_id,device_key,scope,expires,kind) VALUES(?,?,?,?,?,?)",
                (hash_token(refresh), client_id, device_key, scope, t + 30 * 86400, "refresh"),
            )
            c.execute("COMMIT")
        return 200, {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in": 86400,
            "scope": scope,
        }
    elif grant_type == "refresh_token":
        refresh = (params.get("refresh_token") or [""])[0]
        if not refresh:
            return 400, {"error": "invalid_request"}
        with contextlib.closing(connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT client_id,device_key,scope,expires FROM oauth_tokens WHERE token_hash=? AND kind='refresh'",
                (hash_token(refresh),),
            ).fetchone()
            if not row or row[3] <= t:
                c.execute("ROLLBACK")
                return 400, {"error": "invalid_grant"}
            client_id, device_key, scope, _ = row
            if not c.execute("SELECT 1 FROM devices WHERE push_key=? AND approved=1", (device_key,)).fetchone():
                c.execute("ROLLBACK")
                return 400, {"error": "invalid_grant"}
            access = "itok_" + secrets.token_urlsafe(32)
            c.execute(
                "INSERT INTO oauth_tokens(token_hash,client_id,device_key,scope,expires,kind) VALUES(?,?,?,?,?,?)",
                (hash_token(access), client_id, device_key, scope, t + 86400, "access"),
            )
            c.execute("COMMIT")
        return 200, {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": 86400,
            "scope": scope,
        }
    return 400, {"error": "unsupported_grant_type"}


def verify_bearer(auth_header):
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    raw = auth_header[7:].strip()
    if not raw:
        return None
    t = now()
    with contextlib.closing(connect()) as c:
        row = c.execute(
            "SELECT o.device_key,o.scope,o.expires FROM oauth_tokens o JOIN devices d ON d.push_key=o.device_key AND d.approved=1 WHERE o.token_hash=? AND o.kind='access'",
            (hash_token(raw),),
        ).fetchone()
    if not row or row[2] <= t:
        return None
    return {"device_key": row[0], "scope": row[1]}


MCP_TOOLS = [
    {
        "name": "list_shortcuts",
        "description": "List all Apple Shortcuts synced from the user's paired iPad, including format (bplist/json/catalog) and action counts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 200}
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_shortcuts",
        "description": "Search synced Apple Shortcuts by shortcut name, action identifier, or parameter contents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1}
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_shortcut",
        "description": "Read the full extracted JSON actions and plist structure of a synced Apple Shortcut by exact or partial name.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "minLength": 1},
                "include_raw_plist": {"type": "boolean", "default": False},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "trigger_shortcut_sync",
        "description": "Send a real APNs push notification to the paired iPad to trigger its Shortcuts automation and sync shortcuts/results back to Oracle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "shortcut_name": {"type": "string", "default": ""},
                "action": {"type": "string", "default": "sync_shortcuts"},
                "title": {"type": "string", "default": "iTorah Bridge"},
                "body": {"type": "string", "default": ""},
                "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 15, "default": 10},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "send_push_notification",
        "description": "Send a push notification via APNs to the paired iPad.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "minLength": 1},
                "body": {"type": "string", "minLength": 1},
                "subtitle": {"type": "string", "default": ""},
                "group": {"type": "string", "default": ""},
            },
            "required": ["title", "body"],
            "additionalProperties": False,
        },
    },
]


def call_mcp_tool(name, args, device_key):
    if name == "list_shortcuts":
        limit = max(1, min(500, int(args.get("limit", 200))))
        with contextlib.closing(connect()) as c:
            rows = c.execute(
                "SELECT name,source_format,action_count,note,updated_at FROM shortcuts_cache WHERE device_key=? ORDER BY updated_at DESC, name ASC LIMIT ?",
                (device_key, limit),
            ).fetchall()
        items = [
            {"name": r[0], "source_format": r[1], "action_count": r[2], "note": r[3], "updated_at": r[4]}
            for r in rows
        ]
        return {"shortcuts": items, "count": len(items)}

    if name == "search_shortcuts":
        q = str(args.get("query") or "").strip().lower()
        if not q:
            raise ValueError("query is required")
        with contextlib.closing(connect()) as c:
            rows = c.execute(
                "SELECT name,source_format,action_count,actions_json,note,updated_at FROM shortcuts_cache WHERE device_key=?",
                (device_key,),
            ).fetchall()
        matches = []
        for r in rows:
            s_name, fmt, count, actions_json, note, updated_at = r
            haystack = f"{s_name}\n{actions_json or ''}\n{note or ''}".lower()
            if q in haystack:
                matches.append(
                    {"name": s_name, "source_format": fmt, "action_count": count, "note": note, "updated_at": updated_at}
                )
        return {"query": q, "matches": matches, "count": len(matches)}

    if name == "read_shortcut":
        target = str(args.get("name") or "").strip()
        include_raw = bool(args.get("include_raw_plist", False))
        if not target:
            raise ValueError("name is required")
        with contextlib.closing(connect()) as c:
            row = c.execute(
                "SELECT name,source_format,action_count,actions_json,raw_plist_json,note,raw_sha256,updated_at FROM shortcuts_cache WHERE device_key=? AND lower(name)=lower(?)",
                (device_key, target),
            ).fetchone()
            if not row:
                row = c.execute(
                    "SELECT name,source_format,action_count,actions_json,raw_plist_json,note,raw_sha256,updated_at FROM shortcuts_cache WHERE device_key=? AND lower(name) LIKE ? ORDER BY updated_at DESC LIMIT 1",
                    (device_key, f"%{target.lower()}%"),
                ).fetchone()
        if not row:
            return {"found": False, "name": target, "error": "Shortcut not found in cache; run trigger_shortcut_sync first."}
        res = {
            "found": True,
            "name": row[0],
            "source_format": row[1],
            "action_count": row[2],
            "actions": json.loads(row[3]) if row[3] else [],
            "note": row[5],
            "sha256": row[6],
            "updated_at": row[7],
        }
        if include_raw and row[4]:
            res["raw_plist"] = json.loads(row[4])
        return res

    if name == "trigger_shortcut_sync":
        req_id = "req_" + secrets.token_hex(12)
        action = str(args.get("action") or "sync_shortcuts")[:128]
        shortcut_name = str(args.get("shortcut_name") or "").strip()[:256]
        title = str(args.get("title") or "iTorah Bridge")[:256]
        body = str(args.get("body") or f"Ref: {req_id}")[:1024]
        wait_seconds = max(0, min(15, int(args.get("wait_seconds", 10))))
        bridge_payload = {
            "id": req_id,
            "action": action,
            "delivery": "visible",
            "title": title,
            "body": body,
            "schedule_local": True,
        }
        if shortcut_name:
            bridge_payload["shortcut_name"] = shortcut_name
        bridge_str = json.dumps(bridge_payload, separators=(",", ":"))
        t = now()
        ev = threading.Event()
        with BRIDGE_LOCK:
            BRIDGE_WAITERS[req_id] = ev
        try:
            with contextlib.closing(connect()) as c:
                c.execute("BEGIN IMMEDIATE")
                c.execute(
                    """INSERT INTO bridge_requests(
                        request_id,device_key,action,shortcut_name,status,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?)""",
                    (req_id, device_key, action, shortcut_name or None, "dispatched", t, t),
                )
                c.execute("COMMIT")
            push_status, push_resp = push(
                {
                    "device_key": device_key,
                    "title": "iTorah Remote Sync",
                    "body": body,
                    "group": "itorah-bridge",
                    "id": req_id,
                    "itorah_bridge": bridge_str,
                },
                allow_bridge=True,
            )
            if push_status != 200:
                return {"request_id": req_id, "dispatched": False, "push_status": push_status, "error": push_resp.get("message")}
            if wait_seconds > 0:
                ev.wait(timeout=wait_seconds)
            with contextlib.closing(connect()) as c:
                row = c.execute(
                    "SELECT status,result_text,parsed_summary_json,error,updated_at FROM bridge_requests WHERE request_id=?",
                    (req_id,),
                ).fetchone()
            return {
                "request_id": req_id,
                "dispatched": True,
                "status": row[0] if row else "dispatched",
                "result_text": row[1] if row else None,
                "synced_items": json.loads(row[2]) if row and row[2] else [],
                "error": row[3] if row else None,
                "updated_at": row[4] if row else t,
            }
        finally:
            with BRIDGE_LOCK:
                BRIDGE_WAITERS.pop(req_id, None)

    if name == "send_push_notification":
        title = str(args.get("title") or "").strip()
        body = str(args.get("body") or "").strip()
        subtitle = str(args.get("subtitle") or "").strip()
        group = str(args.get("group") or "").strip()
        payload = {"device_key": device_key, "title": title, "body": body}
        if subtitle:
            payload["subtitle"] = subtitle
        if group:
            payload["group"] = group
        status, resp = push(payload)
        return {"status": status, "result": resp}

    raise ValueError(f"Unknown tool: {name}")


def handle_mcp_rpc(req, auth):
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or "method" not in req:
        return 400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid JSON-RPC request"}}
    rpc_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return 202, b""
    if method == "ping":
        return 200, {"jsonrpc": "2.0", "id": rpc_id, "result": {}}
    if method == "initialize":
        proto = params.get("protocolVersion") if isinstance(params, dict) else None
        return 200, {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": proto or "2025-03-26",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "itorah-shortcuts-hub-mcp", "version": "1.0.0"},
            },
        }
    if method == "tools/list":
        return 200, {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        tname = params.get("name") if isinstance(params, dict) else None
        targs = params.get("arguments") if isinstance(params, dict) else {}
        try:
            out = call_mcp_tool(tname, targs or {}, auth["device_key"])
            return 200, {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                    "structuredContent": out,
                    "isError": False,
                },
            }
        except Exception as exc:
            return 200, {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }
    return 200, {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


class Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def setup(self):
        self.request.settimeout(30)
        super().setup()

    def log_message(self, fmt, *args):
        pass

    def respond(self, status, body, content_type="application/json", extra_headers=None):
        if isinstance(body, dict):
            body = json.dumps(body, separators=(",", ":")).encode()
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def normalize_path(self, raw_path):
        if raw_path == PREFIX:
            return "/"
        if raw_path.startswith(PREFIX + "/"):
            return raw_path[len(PREFIX):]
        if raw_path == f"/.well-known/oauth-authorization-server{PREFIX}":
            return "/.well-known/oauth-authorization-server"
        if raw_path == f"/.well-known/oauth-protected-resource{PREFIX}/mcp":
            return "/.well-known/oauth-protected-resource"
        return raw_path

    def route(self, *, allow_query_paths=()):
        u = urlsplit(self.path)
        if u.fragment:
            return None, {}
        path = self.normalize_path(u.path)
        if u.query:
            if path not in allow_query_paths:
                return None, {}
            return path, parse_qs(u.query, keep_blank_values=True)
        return path, {}

    def read_body(self, limit):
        if self.headers.get("Transfer-Encoding"):
            raise ValueError("Chunked transfer unsupported")
        size = int(self.headers.get("Content-Length", "-1"))
        if not 1 <= size <= limit:
            raise ValueError("Invalid content length")
        return self.rfile.read(size)

    def do_GET(self):
        p, query = self.route(allow_query_paths=("/oauth/authorize",))
        if p in ("/ping", "/healthz"):
            s, b = backend(p)
            self.respond(
                200 if s == 200 else 503,
                b if s == 200 else {"code": 503, "message": "Backend unavailable"},
                "text/plain" if p == "/healthz" and s == 200 else "application/json",
            )
        elif p == "/":
            self.respond(200, {"service": "iTorah Push", "mode": "production" if DELIVERY else "staging", "apns_delivery": DELIVERY})
        elif p == "/.well-known/oauth-authorization-server":
            self.respond(200, oauth_metadata())
        elif p == "/.well-known/oauth-protected-resource":
            self.respond(200, oauth_protected_resource())
        elif p == "/oauth/authorize":
            ctx, err = validate_authorize_params(query)
            if err:
                self.respond(400, {"error": "invalid_request", "error_description": err})
                return
            self.respond(200, render_authorize_html(ctx), content_type="text/html; charset=utf-8")
        elif p == "/mcp":
            self.respond(405, {"error": "Use authenticated JSON-RPC POST"}, extra_headers={"Allow": "POST"})
        elif p in ("/register", "/register/challenge", "/register/attest", "/push", "/bridge/result", "/bridge/mcp-code"):
            self.respond(405, {"code": 405, "message": "Use authenticated JSON POST"})
        else:
            self.respond(404, {"code": 404, "message": "Not found"})

    do_HEAD = do_GET

    def do_POST(self):
        p, _ = self.route()
        if p is None:
            self.respond(404, {"code": 404, "message": "Not found"})
            return

        if p in ("/oauth/authorize", "/oauth/approve"):
            ctype = (self.headers.get_content_type() or "").lower()
            try:
                raw = self.read_body(MAX_CONTROL_BODY).decode("utf-8")
                params = json.loads(raw) if ctype == "application/json" else parse_qs(raw, keep_blank_values=True)
                if isinstance(params, dict) and ctype == "application/json":
                    params = {k: [str(v)] for k, v in params.items()}
            except (ValueError, UnicodeDecodeError):
                self.respond(400, {"error": "invalid_request"})
                return
            ctx, err = validate_authorize_params(params)
            if err:
                self.respond(400, {"error": "invalid_request", "error_description": err})
                return
            mcp_code = (params.get("mcp_code") or [""])[0].strip()
            t = now()
            device_key = None
            if re.fullmatch(r"[0-9]{8}", mcp_code):
                with contextlib.closing(connect()) as c:
                    c.execute("BEGIN IMMEDIATE")
                    row = c.execute(
                        "SELECT m.device_key FROM mcp_pair_codes m JOIN devices d ON d.push_key=m.device_key AND d.approved=1 WHERE m.code=? AND m.used=0 AND m.expires>?",
                        (mcp_code, t),
                    ).fetchone()
                    if row:
                        device_key = row[0]
                        c.execute("UPDATE mcp_pair_codes SET used=1 WHERE code=?", (mcp_code,))
                        auth_code = "ac_" + secrets.token_urlsafe(24)
                        c.execute(
                            """INSERT INTO oauth_codes(
                                code,client_id,redirect_uri,code_challenge,code_challenge_method,scope,device_key,expires)
                               VALUES(?,?,?,?,?,?,?,?)""",
                            (
                                auth_code,
                                ctx["client_id"],
                                ctx["redirect_uri"],
                                ctx["code_challenge"],
                                ctx["code_challenge_method"],
                                ctx["scope"],
                                device_key,
                                t + 300,
                            ),
                        )
                        c.execute("COMMIT")
                    else:
                        c.execute("ROLLBACK")
            if not device_key:
                self.respond(
                    400,
                    render_authorize_html(ctx, "Invalid or expired 8-digit MCP pairing code."),
                    content_type="text/html; charset=utf-8",
                )
                return
            location = append_query(ctx["redirect_uri"], {"code": auth_code, "state": ctx["state"]})
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if p == "/oauth/token":
            ctype = (self.headers.get_content_type() or "").lower()
            try:
                raw = self.read_body(MAX_CONTROL_BODY).decode("utf-8")
                params = json.loads(raw) if ctype == "application/json" else parse_qs(raw, keep_blank_values=True)
                if isinstance(params, dict) and ctype == "application/json":
                    params = {k: [str(v)] for k, v in params.items()}
                s, b = oauth_exchange_token(params)
            except (ValueError, UnicodeDecodeError):
                s, b = 400, {"error": "invalid_request"}
            self.respond(s, b)
            return

        if p == "/oauth/register":
            if self.headers.get_content_type() != "application/json":
                self.respond(415, {"error": "invalid_client_metadata"})
                return
            try:
                obj = json.loads(self.read_body(MAX_CONTROL_BODY))
                if not isinstance(obj, dict):
                    raise ValueError()
                s, b = oauth_register_client(obj)
            except (ValueError, UnicodeError):
                s, b = 400, {"error": "invalid_client_metadata"}
            self.respond(s, b)
            return

        if p == "/mcp":
            auth = verify_bearer(self.headers.get("Authorization", ""))
            if not auth:
                self.respond(
                    401,
                    {"error": "unauthorized"},
                    extra_headers={
                        "WWW-Authenticate": f'Bearer resource_metadata="{PUBLIC_URL}/.well-known/oauth-protected-resource"'
                    },
                )
                return
            if self.headers.get_content_type() != "application/json":
                self.respond(415, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON required"}})
                return
            try:
                req = json.loads(self.read_body(MAX_CONTROL_BODY))
            except (ValueError, UnicodeError):
                self.respond(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}})
                return
            s, b = handle_mcp_rpc(req, auth)
            self.respond(s, b)
            return

        if p not in ("/register", "/register/challenge", "/register/attest", "/push", "/bridge/result", "/bridge/mcp-code"):
            self.respond(404, {"code": 404, "message": "Not found"})
            return
        if self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
            self.respond(415, {"code": 415, "message": "JSON required"})
            return
        limit = MAX_RESULT_BODY if p == "/bridge/result" else MAX_CONTROL_BODY if p == "/register/attest" else MAX_BODY
        try:
            obj = json.loads(self.read_body(limit))
            if not isinstance(obj, dict):
                raise ValueError()
        except (ValueError, UnicodeError, TimeoutError):
            self.respond(400, {"code": 400, "message": "Invalid request"})
            return
        try:
            if p == "/register":
                s, b = register(obj)
            elif p == "/register/challenge":
                s, b = attest_challenge(obj)
            elif p == "/register/attest":
                s, b = attest_register(obj)
            elif p == "/push":
                s, b = push(obj)
            elif p == "/bridge/result":
                s, b = handle_bridge_result(obj)
            else:
                s, b = handle_mcp_code_request(obj)
        except (OSError, sqlite3.Error, ImportError):
            s, b = 503, {"code": 503, "message": "Service unavailable"}
        self.respond(s, b)


class BoundedServer(ThreadingHTTPServer):
    daemon_threads = True

    def process_request(self, request, client_address):
        if not SLOTS.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            SLOTS.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            SLOTS.release()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--approve", metavar="PAIRING_CODE")
    ap.add_argument("--mcp-code", metavar="DEVICE_KEY")
    ap.add_argument("--revoke-installation", metavar="INSTALLATION_DIGEST")
    ap.add_argument("--port", type=int, default=38263)
    args = ap.parse_args()
    if args.approve:
        approve(args.approve)
    elif args.revoke_installation:
        revoke_installation(args.revoke_installation)
    elif args.mcp_code:
        code = mint_mcp_code_for_key(args.mcp_code.strip())
        if not code:
            raise SystemExit("No approved device matched that device_key")
        print(code)
    else:
        with contextlib.closing(connect()):
            pass
        BoundedServer(("127.0.0.1", args.port), Gateway).serve_forever()
