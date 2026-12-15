"""Minimal deployment status endpoint. No prospects, email or auth secrets exposed.

This is a safe infrastructure placeholder, NOT the eventual SDR dashboard.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = urlsplit(self.path).path.rstrip("/") or "/"
        if route == "/healthz":
            payload = json.dumps({"ok": True, "component": "empathra-sdr"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif route == "/":
            payload = ("""
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Empathra SDR · Setup</title>
<style>body{margin:0;background:#f3effb;color:#302052;font:16px system-ui,sans-serif;min-height:100vh;display:grid;place-items:center}
main{background:white;border-radius:20px;max-width:600px;padding:36px;box-shadow:0 10px 40px #30205212;margin:24px}
h1{margin-top:0}span{color:#6945bd;font-weight:700}p{line-height:1.55}</style>
</head><body><main><span>EMPATHRA</span><h1>SDR infrastructure</h1>
<p>This separate service is installed for setup and testing only.</p>
<p><strong>Outbound sending is disabled.</strong> No prospect information is served on this public page.</p>
<p>The actual SDR dashboard requires private authentication and durable storage before launch.</p>
</main></body></html>""").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            payload = json.dumps({"ok": False, "component": "empathra-sdr", "error": "unknown_path", "requested_path": route[:120]}).encode()
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt, *args):
        # Avoid leaking arbitrary requested URLs or query strings into deployment logs.
        pass


if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
