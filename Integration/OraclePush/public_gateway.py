#!/usr/bin/env python3
"""Public iTorah push ingress. Approval is available ONLY via the local CLI."""
import argparse, contextlib, hashlib, json, os, re, secrets, sqlite3, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

DB = Path(os.environ.get("ITORAH_PAIRING_DB", "/mnt/development/services/itorah-push/data/pairing.sqlite3"))
BACKEND = os.environ.get("ITORAH_BACKEND", "http://127.0.0.1:38260").rstrip("/")
DELIVERY = os.environ.get("ITORAH_DELIVERY_READY", "0") == "1"
PREFIX = "/itorah-push"
TTL = 900
MAX_BODY = 8192
HEX = re.compile(r"^[a-f0-9]{64}$")
TOKEN = re.compile(r"^[a-fA-F0-9]{32,160}$")
PUSH_FIELDS = {"title", "subtitle", "body", "group", "sound", "level", "ttl", "id"}
SLOTS = threading.BoundedSemaphore(24)

def connect():
    os.umask(0o077)
    DB.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    c = sqlite3.connect(DB, timeout=5, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("""CREATE TABLE IF NOT EXISTS devices(
        installation TEXT PRIMARY KEY, code TEXT UNIQUE, expires INTEGER,
        approved INTEGER NOT NULL DEFAULT 0, push_key TEXT UNIQUE,
        last_seen INTEGER NOT NULL, last_push INTEGER NOT NULL DEFAULT 0)""")
    return c

def now():
    return int(time.time())

def hash_secret(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()

def backend(path, obj=None):
    request = Request(BACKEND + path, data=None if obj is None else json.dumps(obj).encode(),
                      headers={"Content-Type":"application/json"}, method="GET" if obj is None else "POST")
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
    if not isinstance(secret,str) or not HEX.fullmatch(secret) or not isinstance(token,str) or not TOKEN.fullmatch(token):
        return 400, {"code":400,"message":"Invalid registration"}
    identity = hash_secret(secret)
    t = now()
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM devices WHERE approved=0 AND expires<=?", (t,))
        row = c.execute("SELECT code,expires,approved,push_key FROM devices WHERE installation=?", (identity,)).fetchone()
        if not row:
            if c.execute("SELECT count(*) FROM devices WHERE approved=0").fetchone()[0] >= 64:
                c.execute("COMMIT")
                return 429, {"code":429,"message":"Pairing capacity reached; try later"}
            while True:
                code = f"{secrets.randbelow(100000000):08d}"
                if not c.execute("SELECT 1 FROM devices WHERE code=?", (code,)).fetchone(): break
            c.execute("INSERT INTO devices(installation,code,expires,last_seen) VALUES(?,?,?,?)", (identity,code,t+TTL,t))
            c.execute("COMMIT")
            return 202, {"code":202,"data":{"state":"pending","pairing_code":code,"expires_in":TTL}}
        code, expiry, approved, key = row
        if not approved:
            c.execute("COMMIT")
            return 202, {"code":202,"data":{"state":"pending","pairing_code":code,"expires_in":max(0,expiry-t)}}
        c.execute("UPDATE devices SET last_seen=? WHERE installation=?", (t,identity))
        c.execute("COMMIT")
    status, raw = backend("/register",{"device_key":key,"device_token":token.lower(),"device_type":"ios"})
    if status != 200:
        return 503, {"code":503,"message":"Registration backend unavailable"}
    try:
        response = json.loads(raw)
        if response.get("code") != 200 or response.get("data",{}).get("device_key") != key:
            raise ValueError()
    except (ValueError,TypeError,AttributeError):
        return 503, {"code":503,"message":"Registration backend unavailable"}
    return 200, {"code":200,"data":{"state":"paired","key":key}}

def approve(code):
    if not re.fullmatch(r"[0-9]{8}",code):
        raise SystemExit("Expected an eight-digit code shown on the owner's device")
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT installation FROM devices WHERE code=? AND approved=0 AND expires>?",(code,now())).fetchone()
        if not row:
            c.execute("ROLLBACK")
            raise SystemExit("No live pending request")
        c.execute("UPDATE devices SET approved=1,push_key=?,code=NULL,expires=NULL WHERE installation=?",(secrets.token_hex(32),row[0]))
        c.execute("COMMIT")
    print("Pairing approved. Device must refresh registration.")

def push(obj):
    key=obj.get("device_key","")
    if not isinstance(key,str) or not HEX.fullmatch(key):
        return 401,{"code":401,"message":"Unauthorized"}
    if any(k not in PUSH_FIELDS|{"device_key"} for k in obj):
        return 400,{"code":400,"message":"Unsupported push field"}
    for k,v in obj.items():
        if k=="device_key":continue
        if k=="ttl":
            if type(v) is not int or not 0<=v<=86400:return 400,{"code":400,"message":"Invalid ttl"}
        elif not isinstance(v,str) or len(v.encode())>2048:
            return 400,{"code":400,"message":"Invalid push field"}
    if obj.get("level","active") not in ("active","passive"):
        return 400,{"code":400,"message":"Unsupported notification level"}
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT last_push FROM devices WHERE push_key=? AND approved=1",(key,)).fetchone()
        if row is None:
            c.execute("ROLLBACK")
            return 401,{"code":401,"message":"Unauthorized"}
        if not DELIVERY:
            c.execute("ROLLBACK")
            return 503,{"code":503,"message":"APNs delivery is not enabled"}
        t=now()
        if t-row[0]<2:
            c.execute("ROLLBACK")
            return 429,{"code":429,"message":"Too many requests"}
        c.execute("UPDATE devices SET last_push=? WHERE push_key=?",(t,key))
        c.execute("COMMIT")
    status, raw=backend("/push",obj)
    if status != 200:
        return 502,{"code":502,"message":"APNs delivery failed"}
    try:
        if json.loads(raw).get("code") != 200:raise ValueError()
    except (ValueError,TypeError,AttributeError):
        return 502,{"code":502,"message":"APNs delivery failed"}
    return 200,{"code":200,"message":"Accepted by APNs"}

class Gateway(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def setup(self):
        self.request.settimeout(10)
        super().setup()
    def log_message(self, fmt, *args):pass
    def respond(self,status,body,content_type="application/json"):
        if isinstance(body,dict):body=json.dumps(body,separators=(",",":")).encode()
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(body)
    def route(self):
        u=urlsplit(self.path)
        if u.query or u.fragment:return None
        path=u.path
        if path==PREFIX:return "/"
        if path.startswith(PREFIX+"/"):return path[len(PREFIX):]
        return path
    def do_GET(self):
        p=self.route()
        if p in ("/ping","/healthz"):
            s,b=backend(p)
            self.respond(200 if s==200 else 503,b if s==200 else {"code":503,"message":"Backend unavailable"},
                         "text/plain" if p=="/healthz" and s==200 else "application/json")
        elif p=="/":
            self.respond(200,{"service":"iTorah Push","mode":"production" if DELIVERY else "staging","apns_delivery":DELIVERY})
        elif p in ("/register","/push"):
            self.respond(405,{"code":405,"message":"Use authenticated JSON POST"})
        else:self.respond(404,{"code":404,"message":"Not found"})
    do_HEAD=do_GET
    def do_POST(self):
        p=self.route()
        if p not in ("/register","/push"):
            self.respond(404,{"code":404,"message":"Not found"});return
        if self.headers.get("Transfer-Encoding") or self.headers.get_content_type()!="application/json":
            self.respond(415,{"code":415,"message":"JSON required"});return
        try:
            size=int(self.headers.get("Content-Length","-1"))
            if not 1<=size<=MAX_BODY:raise ValueError()
            obj=json.loads(self.rfile.read(size))
            if not isinstance(obj,dict):raise ValueError()
        except (ValueError,UnicodeError,TimeoutError):
            self.respond(400,{"code":400,"message":"Invalid request"});return
        try:
            s,b=register(obj) if p=="/register" else push(obj)
        except (OSError,sqlite3.Error):
            s,b=503,{"code":503,"message":"Service unavailable"}
        self.respond(s,b)

class BoundedServer(ThreadingHTTPServer):
    daemon_threads=True
    def process_request(self,request,client_address):
        if not SLOTS.acquire(blocking=False):
            self.shutdown_request(request);return
        try:super().process_request(request,client_address)
        except BaseException:
            SLOTS.release();raise
    def process_request_thread(self,request,client_address):
        try:super().process_request_thread(request,client_address)
        finally:SLOTS.release()

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--approve",metavar="PAIRING_CODE")
    ap.add_argument("--port",type=int,default=38263)
    args=ap.parse_args()
    if args.approve:approve(args.approve)
    else:
        with contextlib.closing(connect()):pass
        BoundedServer(("127.0.0.1",args.port),Gateway).serve_forever()
