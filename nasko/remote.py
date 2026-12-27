"""Phone / LAN access: HTTPS with a self-signed certificate, a PIN login and rate limiting."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import ipaddress
import secrets
import socket
import time
from pathlib import Path

from . import config

COOKIE = "nasko_auth"
_CERT_DIR = config.DATA_DIR / "certs"
_fails: dict[str, list[float]] = {}


def enabled() -> bool:
    return config.REMOTE_ACCESS


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _stored(name: str, make) -> str:
    path = config.DATA_DIR / name
    if path.exists():
        return path.read_text().strip()
    value = make()
    path.write_text(value)
    return value


def pin() -> str:
    return config.REMOTE_PIN or _stored("remote_pin.txt", lambda: f"{secrets.randbelow(10**6):06d}")


def _secret() -> bytes:
    return _stored("remote_secret.txt", lambda: secrets.token_hex(32)).encode()


def make_cookie() -> str:
    return hmac.new(_secret(), pin().encode(), hashlib.sha256).hexdigest()


def authed(cookie: str | None) -> bool:
    return bool(cookie) and hmac.compare_digest(cookie, make_cookie())


def try_login(ip: str, attempt: str) -> tuple[bool, str]:
    """Five wrong PINs in a minute locks that address out for a minute."""
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < 60]
    if len(recent) >= 5:
        return False, "Too many tries. Wait a minute."
    if hmac.compare_digest(attempt.strip(), pin()):
        _fails.pop(ip, None)
        return True, ""
    recent.append(now)
    _fails[ip] = recent
    return False, "Wrong PIN."


def ensure_cert() -> tuple[str, str]:
    """Create (once) a self-signed certificate valid for this PC's LAN address."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    _CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert_path, key_path = _CERT_DIR / "nasko.crt", _CERT_DIR / "nasko.key"
    ip = lan_ip()
    marker = _CERT_DIR / "ip.txt"
    if cert_path.exists() and key_path.exists() and marker.exists() and marker.read_text() == ip:
        return str(cert_path), str(key_path)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NaskoJarvis")])
    san = x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address(ip))])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=825)).add_extension(san, critical=False).sign(key, hashes.SHA256()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                           serialization.NoEncryption()))
    marker.write_text(ip)
    return str(cert_path), str(key_path)


def url() -> str:
    return f"https://{lan_ip()}:{config.REMOTE_PORT}"


def qr_svg(text: str) -> str:
    try:
        import segno
    except ImportError:
        return ""
    import io

    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=5, border=1, dark="#7ee8ff", light=None, xmldecl=False)
    return buf.getvalue().decode()


LOGIN_HTML = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NaskoJarvis</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#050e16;color:#d6eef5;font:16px system-ui,sans-serif}
form{display:grid;gap:14px;width:min(320px,86vw);text-align:center}h1{font-weight:600;margin:0 0 4px}
input{padding:14px;font-size:22px;text-align:center;letter-spacing:.3em;background:#08202e;color:#d6eef5;border:1px solid #15394d;border-radius:10px}
button{padding:13px;font-size:17px;font-weight:600;background:#7ee8ff;border:0;border-radius:10px;color:#03212c}
p{margin:0;color:#ff6b57;min-height:1.3em}</style></head><body>
<form id="f"><h1>NaskoJarvis</h1><input id="pin" inputmode="numeric" autocomplete="one-time-code" placeholder="PIN" autofocus>
<button>Unlock</button><p id="err"></p></form>
<script>f.onsubmit=async e=>{e.preventDefault();const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({pin:pin.value})});if(r.ok)location.href='/';else{const j=await r.json().catch(()=>({}));err.textContent=j.error||'Failed';pin.value=''}}</script>
</body></html>"""
