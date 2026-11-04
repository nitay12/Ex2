"""Ultrasonic TOTP attendance - proof of concept server.

Stdlib only. Serves the lecturer page (broadcasts the code as ultrasound) and the
student page (listens through the mic and checks in). HTTPS is required because
phone browsers only allow microphone access on secure origins, so a self-signed
certificate is generated on first run with openssl.

    python server.py [--port 8443] [--step 30]
"""

import argparse
import csv
import hashlib
import hmac
import io
import json
import math
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
CERTS = ROOT / "certs"

BANDS = {
    "ultrasonic": {"base": 18000, "spacing": 150},
    "near-ultrasonic": {"base": 16000, "spacing": 150},
    "audible": {"base": 1500, "spacing": 150},
}


def rounded(value) -> float | None:
    """Client-reported number, or None if it is missing or not finite."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 1) if math.isfinite(number) else None


def load_lecturer_key() -> str:
    """Keep the lecturer key stable across restarts so saved links keep working."""
    path = ROOT / "lecturer_key.txt"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(6))
    return path.read_text().strip()


# ---------- TOTP (RFC 4226 / 6238) ----------

def hotp(secret: bytes, counter: int, digits: int = 6) -> str:
    mac = hmac.new(secret, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


class Session:
    """One lecture: a TOTP secret, the current audio band and the attendance list."""

    def __init__(self, step: int):
        self.secret = secrets.token_bytes(20)
        self.step = step
        self.band = "ultrasonic"
        self.lecturer_key = load_lecturer_key()
        self.attendance: dict[str, dict] = {}
        self.lock = threading.Lock()

    def window(self, now: float | None = None) -> int:
        return int((now or time.time()) // self.step)

    def current_code(self) -> dict:
        now = time.time()
        return {
            "code": hotp(self.secret, self.window(now)),
            "remaining": round(self.step - now % self.step, 1),
            "step": self.step,
        }

    def verify(self, code: str) -> bool:
        # Accept the current window and the previous one (audio lag / rollover).
        w = self.window()
        return any(hmac.compare_digest(hotp(self.secret, c), code) for c in (w, w - 1))

    def check_in(self, student_id: str, name: str, code: str,
                 signal_db=None, listen_seconds=None) -> tuple[bool, str]:
        if not student_id or not name:
            return False, "Student ID and name are required."
        if not self.verify(code):
            return False, "Code expired or invalid - keep listening."
        with self.lock:
            if student_id in self.attendance:
                return True, "You are already checked in."
            self.attendance[student_id] = {
                "studentId": student_id,
                "name": name,
                "time": datetime.now().strftime("%H:%M:%S"),
                "signalDb": rounded(signal_db),
                "listenSeconds": rounded(listen_seconds),
            }
        return True, "Checked in!"


# ---------- HTTP ----------

class Handler(BaseHTTPRequestHandler):
    session: Session
    student_url: str

    def log_message(self, fmt, *args):
        if "/api/code" not in self.path and "/api/attendance" not in self.path:
            super().log_message(fmt, *args)

    def _send(self, status: int, body: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200):
        self._send(status, json.dumps(data).encode(), "application/json")

    def _is_lecturer(self, query: dict) -> bool:
        # The lecturer's own PC needs no key; other devices must pass ?key=.
        if self.client_address[0] in ("127.0.0.1", "::1"):
            return True
        return query.get("key", [""])[0] == self.session.lecturer_key

    def _file(self, name: str):
        path = STATIC / name
        types = {".html": "text/html; charset=utf-8", ".js": "text/javascript"}
        self._send(200, path.read_bytes(), types.get(path.suffix, "application/octet-stream"))

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        s = self.session

        if url.path == "/":
            return self._file("student.html")
        if url.path == "/lecturer":
            return self._file("lecturer.html")
        if url.path == "/modem.js":
            return self._file("modem.js")
        if url.path == "/api/config":
            return self._json({"band": s.band, **BANDS[s.band], "studentUrl": self.student_url})

        if not self._is_lecturer(query):
            if url.path.startswith("/api/") or url.path.endswith(".csv"):
                return self._json({"error": "lecturer key required"}, 403)
            return self._json({"error": "not found"}, 404)

        if url.path == "/api/code":
            return self._json(s.current_code())
        if url.path == "/api/attendance":
            return self._json(list(s.attendance.values()))
        if url.path == "/attendance.csv":
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=["studentId", "name", "time", "signalDb", "listenSeconds"])
            writer.writeheader()
            writer.writerows(s.attendance.values())
            return self._send(200, buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8")
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"ok": False, "message": "bad JSON"}, 400)

        if url.path == "/api/checkin":
            ok, message = self.session.check_in(
                str(body.get("studentId", "")).strip(),
                str(body.get("name", "")).strip(),
                str(body.get("code", "")).strip(),
                body.get("signalDb"),
                body.get("listenSeconds"),
            )
            print(f"  check-in {body.get('studentId')!r} code={body.get('code')} -> {message}")
            return self._json({"ok": ok, "message": message})

        if url.path == "/api/config" and self._is_lecturer(query):
            if body.get("band") in BANDS:
                self.session.band = body["band"]
            return self._json({"band": self.session.band, **BANDS[self.session.band]})

        return self._json({"error": "not found"}, 404)


# ---------- startup ----------

def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def find_openssl() -> str:
    candidates = [
        shutil.which("openssl"),
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files\Git\mingw64\bin\openssl.exe",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise SystemExit("openssl not found - install Git for Windows or put openssl on PATH.")


def ensure_cert(ip: str) -> tuple[Path, Path]:
    cert, key = CERTS / "cert.pem", CERTS / "key.pem"
    marker = CERTS / "ip.txt"
    if cert.exists() and key.exists() and marker.exists() and marker.read_text() == ip:
        return cert, key
    CERTS.mkdir(exist_ok=True)
    subprocess.run([
        find_openssl(), "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365",
        "-keyout", str(key), "-out", str(cert),
        "-subj", "/CN=attendance-poc",
        "-addext", f"subjectAltName=IP:{ip},IP:127.0.0.1,DNS:localhost",
    ], check=True, capture_output=True)
    marker.write_text(ip)
    return cert, key


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--step", type=int, default=30, help="TOTP window in seconds")
    parser.add_argument("--http", action="store_true",
                        help="plain HTTP (mic then only works on localhost; for local testing)")
    args = parser.parse_args()

    ip = lan_ip()
    scheme = "http" if args.http else "https"
    session = Session(args.step)
    Handler.session = session
    Handler.student_url = f"{scheme}://{ip}:{args.port}/"

    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    if not args.http:
        cert, key = ensure_cert(ip)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)

    print("Ultrasonic attendance POC")
    print(f"  Lecturer (this PC): {scheme}://localhost:{args.port}/lecturer")
    print(f"  Lecturer (other device): {scheme}://{ip}:{args.port}/lecturer?key={session.lecturer_key}")
    print(f"  Student (phone): {scheme}://{ip}:{args.port}/")
    if not args.http:
        print("  Self-signed certificate: accept the browser warning (Advanced -> Proceed).")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
