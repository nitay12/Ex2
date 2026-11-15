"""Class code: HOTP/TOTP (RFC 4226 / 6238), HMAC-SHA1, 6 digits, 30 s step.

Verifies the current and the previous window, and tells the caller whether a
previous-window code arrived more than ``grace_s`` seconds after rotation.
"""
from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass


def hotp(secret: bytes, counter: int, digits: int = 6) -> str:
    mac = hmac.new(secret, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def totp(secret: bytes, now: float, step: int = 30) -> str:
    return hotp(secret, int(now // step))


def seconds_to_rotation(now: float, step: int = 30) -> float:
    return step - (now % step)


@dataclass
class CodeCheck:
    valid: bool
    window: str = ""          # "current" | "previous" | ""
    late: bool = False         # previous-window code beyond the grace period
    seconds_after_rotation: float = 0.0


def verify(secret: bytes, code: str, now: float, step: int = 30, grace_s: float = 5.0) -> CodeCheck:
    code = (code or "").strip()
    if len(code) != 6 or not code.isdigit():
        return CodeCheck(False)
    counter = int(now // step)
    if hmac.compare_digest(code, hotp(secret, counter)):
        return CodeCheck(True, "current")
    if hmac.compare_digest(code, hotp(secret, counter - 1)):
        after = now - counter * step
        return CodeCheck(True, "previous", after > grace_s, after)
    return CodeCheck(False)


def short_code(secret: bytes, label: str, counter: int, length: int = 10) -> str:
    """Short URL-safe code for the QR fallback (separate key space from TOTP)."""
    mac = hmac.new(secret, f"{label}:{counter}".encode(), hashlib.sha256).hexdigest()
    return mac[:length]
