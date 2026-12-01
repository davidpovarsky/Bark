#!/usr/bin/env python3
"""Tests for iTorah public_gateway: pairing, push, .shortcut plist/AEA1/JSON decoding, OAuth PKCE, and MCP."""
import base64
import hashlib
import json
import os
import plistlib
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MockBackendHandler(BaseHTTPRequestHandler):
    pushed = []

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path == "/ping":
            body = json.dumps({"code": 200, "message": "pong"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/healthz":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        obj = json.loads(self.rfile.read(size))
        if self.path == "/register":
            body = json.dumps({"code": 200, "data": {"device_key": obj["device_key"]}}).encode()
        elif self.path == "/push":
            MockBackendHandler.pushed.append(obj)
            body = json.dumps({"code": 200, "message": "success"}).encode()
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def req(url, method="GET", data=None, headers=None):
    hdrs = dict(headers or {})
    if isinstance(data, (dict, list)):
        raw = json.dumps(data).encode()
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(data, str):
        raw = data.encode()
    else:
        raw = data
    r = Request(url, data=raw, headers=hdrs, method=method)
    opener = build_opener(NoRedirect)
    try:
        with opener.open(r, timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", errors="replace")
    except HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", errors="replace")


class GatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "test.sqlite3"
        cls.backend_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockBackendHandler)
        b_port = cls.backend_srv.server_address[1]
        threading.Thread(target=cls.backend_srv.serve_forever, daemon=True).start()

        os.environ["ITORAH_PAIRING_DB"] = str(cls.db_path)
        os.environ["ITORAH_BACKEND"] = f"http://127.0.0.1:{b_port}"
        os.environ["ITORAH_DELIVERY_READY"] = "1"
        os.environ["ITORAH_PUBLIC_URL"] = "https://example.test/itorah-push"

        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "public_gateway",
            Path(__file__).resolve().parent / "public_gateway.py",
        )
        cls.gw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gw)
        with cls.gw.connect():
            pass

        cls.srv = cls.gw.BoundedServer(("127.0.0.1", 0), cls.gw.Gateway)
        cls.port = cls.srv.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}/itorah-push"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.backend_srv.shutdown()
        cls.backend_srv.server_close()
        cls.tmpdir.cleanup()

    def test_01_pairing_and_push_compat(self):
        secret = "a" * 64
        token = "b" * 64
        s, _, body = req(f"{self.base}/register", "POST", {"installation_secret": secret, "devicetoken": token})
        self.assertEqual(s, 202)
        code = json.loads(body)["data"]["pairing_code"]
        self.assertRegex(code, r"^[0-9]{8}$")

        self.gw.approve(code)
        s, _, body = req(f"{self.base}/register", "POST", {"installation_secret": secret, "devicetoken": token})
        self.assertEqual(s, 200)
        key = json.loads(body)["data"]["key"]
        self.__class__.device_key = key

        # Test existing /push field rejections (must not accept arbitrary itorah_bridge from external /push)
        s, _, _ = req(f"{self.base}/push", "POST", {"device_key": key, "title": "t", "body": "b", "itorah_bridge": "x"})
        self.assertEqual(s, 400)

        s, _, _ = req(f"{self.base}/push", "POST", {"device_key": key, "title": "Hello", "body": "World"})
        self.assertEqual(s, 200)

    def test_02_shortcut_plist_aea1_json_and_mcp_oauth_pkce(self):
        # 1. Mint MCP pairing code via device endpoint
        s, _, body = req(f"{self.base}/bridge/mcp-code", "POST", {"device_key": self.device_key})
        self.assertEqual(s, 200)
        mcp_code = json.loads(body)["data"]["mcp_code"]
        self.assertRegex(mcp_code, r"^[0-9]{8}$")

        # 2. Check discovery endpoints
        s, _, body = req(f"http://127.0.0.1:{self.port}/.well-known/oauth-authorization-server/itorah-push")
        self.assertEqual(s, 200)
        self.assertEqual(json.loads(body)["authorization_endpoint"], "https://example.test/itorah-push/oauth/authorize")

        s, _, body = req(f"http://127.0.0.1:{self.port}/.well-known/oauth-protected-resource/itorah-push/mcp")
        self.assertEqual(s, 200)
        self.assertEqual(json.loads(body)["resource"], "https://example.test/itorah-push/mcp")

        # 3. DCR register
        redirect_uri = "https://chatgpt.com/connector_platform_oauth_redirect"
        s, _, body = req(f"{self.base}/oauth/register", "POST", {"redirect_uris": [redirect_uri], "client_name": "ChatGPT"})
        self.assertEqual(s, 201)
        client_id = json.loads(body)["client_id"]

        # 4. PKCE authorize + code exchange
        verifier = "verifier_" + "x" * 40
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        q = urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "mcp:tools",
            "state": "st123",
        })
        s, _, html_body = req(f"{self.base}/oauth/authorize?{q}")
        self.assertEqual(s, 200)
        self.assertIn("Authorize MCP Access", html_body)

        form = urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "mcp:tools",
            "state": "st123",
            "mcp_code": mcp_code,
        })
        s, hdrs, _ = req(f"{self.base}/oauth/authorize", "POST", form, {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(s, 302)
        loc = hdrs.get("Location") or hdrs.get("location")
        qs = parse_qs(urlsplit(loc).query)
        self.assertEqual(qs["state"][0], "st123")
        auth_code = qs["code"][0]

        tok_form = urlencode({
            "grant_type": "authorization_code",
            "code": auth_code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        })
        s, _, body = req(f"{self.base}/oauth/token", "POST", tok_form, {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(s, 200)
        access_token = json.loads(body)["access_token"]

        # 5. Unauthorized /mcp check
        s, _, _ = req(f"{self.base}/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(s, 401)

        # 6. Upload .shortcut binary plist + signed AEA1 file via /bridge/result
        sample_plist = plistlib.dumps({
            "WFWorkflowClientVersion": "2600",
            "WFWorkflowActions": [
                {
                    "WFWorkflowActionIdentifier": "is.workflow.actions.openurl",
                    "WFWorkflowActionParameters": {"WFInput": "https://itorah.com"},
                },
                {
                    "WFWorkflowActionIdentifier": "is.workflow.actions.showresult",
                    "WFWorkflowActionParameters": {"Text": "Shalom"},
                },
            ],
        }, fmt=plistlib.FMT_BINARY)
        s, _, body = req(f"{self.base}/bridge/result", "POST", {
            "device_key": self.device_key,
            "request_id": "manual-sync-test",
            "status": "completed",
            "files": [
                {"filename": "Open Daily Shiur.shortcut", "uti": "com.apple.shortcuts.shortcut", "data_b64": base64.b64encode(sample_plist).decode()},
                {"filename": "SignedSample.shortcut", "uti": "com.apple.shortcuts.shortcut", "data_b64": base64.b64encode(b"AEA1dummy").decode()},
            ],
        })
        self.assertEqual(s, 200)
        res_data = json.loads(body)["data"]
        self.assertEqual(res_data["shortcuts_indexed"], 2)

        # 7. Call MCP tools (list_shortcuts, search_shortcuts, read_shortcut, trigger_shortcut_sync)
        auth_hdr = {"Authorization": f"Bearer {access_token}"}
        s, _, body = req(f"{self.base}/mcp", "POST", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list"
        }, auth_hdr)
        self.assertEqual(s, 200)
        tool_names = [t["name"] for t in json.loads(body)["result"]["tools"]]
        self.assertIn("read_shortcut", tool_names)

        s, _, body = req(f"{self.base}/mcp", "POST", {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "search_shortcuts", "arguments": {"query": "openurl"}}
        }, auth_hdr)
        self.assertEqual(s, 200)
        sc = json.loads(body)["result"]["structuredContent"]
        self.assertEqual(sc["count"], 1)
        self.assertEqual(sc["matches"][0]["name"], "Open Daily Shiur")

        s, _, body = req(f"{self.base}/mcp", "POST", {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "read_shortcut", "arguments": {"name": "Open Daily Shiur"}}
        }, auth_hdr)
        self.assertEqual(s, 200)
        sc = json.loads(body)["result"]["structuredContent"]
        self.assertEqual(sc["action_count"], 2)
        self.assertEqual(sc["actions"][0]["WFWorkflowActionIdentifier"], "is.workflow.actions.openurl")

        # 8. Test trigger_shortcut_sync dispatching APNs push and waking up on /bridge/result
        import contextlib as _cl
        with _cl.closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("UPDATE devices SET last_push=0")
            conn.commit()
        MockBackendHandler.pushed.clear()
        def respond_soon():
            import time as _t
            for _ in range(40):
                if MockBackendHandler.pushed:
                    bridge = json.loads(MockBackendHandler.pushed[-1]["itorah_bridge"])
                    req(f"{self.base}/bridge/result", "POST", {
                        "device_key": self.device_key,
                        "request_id": bridge["id"],
                        "status": "completed",
                        "text": "Synced 1 shortcut",
                        "json": json.dumps([{"name": "Synced Via Push", "WFWorkflowActions": [{"WFWorkflowActionIdentifier": "is.workflow.actions.comment"}]}]),
                    })
                    return
                _t.sleep(0.05)

        t = threading.Thread(target=respond_soon, daemon=True)
        t.start()
        s, _, body = req(f"{self.base}/mcp", "POST", {
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "trigger_shortcut_sync", "arguments": {"wait_seconds": 5}}
        }, auth_hdr)
        self.assertEqual(s, 200)
        sc = json.loads(body)["result"]["structuredContent"]
        self.assertEqual(sc["status"], "completed")
        self.assertEqual(sc["synced_items"][0]["name"], "Synced Via Push")


if __name__ == "__main__":
    unittest.main(verbosity=2)
