"""Runtime settings, read from environment variables (see README)."""
from __future__ import annotations

import ipaddress
import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path


def register_local_bin() -> None:
    """Prepend ./bin/ffmpeg and ./bin/tesseract (from setup_windows_env.ps1) if present."""
    root = Path(__file__).resolve().parent.parent
    current = os.environ.get("PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    for sub in ("ffmpeg", "tesseract"):
        candidate = root / "bin" / sub
        if candidate.is_dir():
            s = str(candidate)
            if s not in parts:
                parts.insert(0, s)
    os.environ["PATH"] = os.pathsep.join(parts)
    tessdata = root / "bin" / "tesseract" / "tessdata"
    if tessdata.is_dir() and not os.environ.get("TESSDATA_PREFIX"):
        os.environ["TESSDATA_PREFIX"] = str(tessdata)


def load_dotenv_file(dotenv_path: Path | None = None) -> None:
    """Load key=value pairs from .env into os.environ (without overriding existing env vars)."""
    path = dotenv_path or (Path(__file__).resolve().parent.parent / ".env")
    if not path.is_file():
        return
    try:
        content = path.read_text(encoding="utf-8-sig")
    except OSError:
        return
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        if k and v:
            os.environ.setdefault(k, v)


def _networks(raw: str) -> list:
    nets = []
    for part in (raw or "").split(","):
        part = part.strip()
        if part:
            nets.append(ipaddress.ip_network(part, strict=False))
    return nets


def lan_ip() -> str | None:
    """This machine's address on the local network, so phones on the same
    Wi-Fi can open links that would otherwise say ``localhost``. Opening a UDP
    socket sends no packets; it only asks the OS which interface it would use."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") else ip


def phone_reachable_base(base: str) -> str:
    """Replace a loopback host in ``base`` with the LAN address, keeping the
    scheme and port. Any other host is returned unchanged."""
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(base)
    if parts.hostname not in ("localhost", "127.0.0.1", "::1"):
        return base
    ip = lan_ip()
    if not ip:
        return base
    netloc = f"{ip}:{parts.port}" if parts.port else ip
    return urlunsplit((parts.scheme, netloc, parts.path, "", "")).rstrip("/")


@dataclass
class Settings:
    data_dir: Path = Path("data")
    lecturer_key: str = ""
    # Public base URL used inside QR codes, e.g. https://nochach.example.com
    # When empty, the request's own base URL is used.
    public_base_url: str = ""
    timezone: str = "Asia/Jerusalem"
    # Campus Wi-Fi verification: public egress ranges of the campus network.
    campus_networks: list = field(default_factory=list)
    # Read the client IP from X-Forwarded-For (set when behind a TLS proxy).
    trust_proxy: bool = False

    # Domain constants (kept here so they are documented in one place).
    code_step_s: int = 30            # class code rotation
    grace_s: float = 5.0             # previous-window code later than this -> flag
    attendance_window_min: int = 15  # auto close after lesson start
    late_after_min: int = 10         # check-ins after this are "late"
    default_duration_min: int = 90   # planned lesson length (for final QR)
    final_qr_min: int = 5            # QR auto-shown this long before planned end
    qr_step_s: int = 10              # QR code rotation
    qr_accept_windows: int = 3       # current + 2 previous QR windows accepted (20-30 s to scan)
    qr_ticket_ttl_s: int = 180       # time to finish first-time setup after scan
    band_switch_ratio: float = 0.40  # error/flag share that triggers band switch
    band_switch_min_events: int = 5
    reaction_window_s: int = 60
    reaction_highlight: float = 0.15
    topic_alert_ratio: float = 0.30
    grouping_interval_s: int = 60
    max_upload_mb: int = 200
    max_pdf_mb: int = 20
    photo_discrepancy_ratio: float = 0.20

    @property
    def db_path(self) -> Path:
        return self.data_dir / "nochach.sqlite3"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def ai_config_path(self) -> Path:
        return self.data_dir / "ai_config.json"

    @classmethod
    def from_env(cls) -> "Settings":
        register_local_bin()
        load_dotenv_file()
        data_dir = Path(os.environ.get("NOCHACH_DATA_DIR", "data"))
        key = os.environ.get("NOCHACH_LECTURER_KEY", "")
        if not key:
            data_dir.mkdir(parents=True, exist_ok=True)
            key_file = data_dir / "lecturer_key.txt"
            if key_file.exists():
                key = key_file.read_text(encoding="utf-8").strip()
            else:
                key = secrets.token_urlsafe(24)
                key_file.write_text(key, encoding="utf-8")
        return cls(
            data_dir=data_dir,
            lecturer_key=key,
            public_base_url=os.environ.get("NOCHACH_PUBLIC_URL", "").rstrip("/"),
            timezone=os.environ.get("NOCHACH_TZ", "Asia/Jerusalem"),
            campus_networks=_networks(os.environ.get("NOCHACH_CAMPUS_NETWORKS", "")),
            trust_proxy=os.environ.get("NOCHACH_TRUST_PROXY", "0") in ("1", "true", "yes"),
        )


def read_ai_config(settings: Settings) -> dict:
    path = settings.ai_config_path
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_ai_config(settings: Settings, data: dict) -> dict:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.ai_config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
