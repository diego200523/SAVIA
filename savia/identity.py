"""Operaciones criptográficas y correo de identidad, sin dependencias del LMS."""

import base64
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import struct
import time
from email.message import EmailMessage
from urllib.parse import quote, urlencode, urlsplit

from cryptography.fernet import Fernet
import qrcode


def mfa_cipher():
    key = os.environ.get("SAVIA_MFA_KEY")
    if not key:
        raise RuntimeError("Configura SAVIA_MFA_KEY antes de habilitar MFA.")
    return Fernet(key.encode("ascii"))


def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def totp_qr(secret, email):
    label = quote("SAVIA:" + email, safe="")
    parameters = urlencode(
        {
            "secret": secret,
            "issuer": "SAVIA",
            "algorithm": "SHA1",
            "digits": 6,
            "period": 30,
        }
    )
    uri = "otpauth://totp/" + label + "?" + parameters
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(uri)
    qr.make(fit=True)
    return qr.get_matrix()


def totp_value(secret, counter):
    key = base64.b32decode(secret, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1000000:06d}"


def totp_counter(secret, code, last_counter=-1, now=None):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        return None
    counter = int(time.time() if now is None else now) // 30
    for candidate in (counter - 1, counter, counter + 1):
        if (
            candidate > last_counter
            and candidate >= 0
            and hmac.compare_digest(totp_value(secret, candidate), code)
        ):
            return candidate
    return None


def recovery_code():
    raw = secrets.token_hex(16).upper()
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def recovery_digest(code):
    if not isinstance(code, str):
        return None
    normalized = code.replace("-", "").replace(" ", "").upper()
    if not re.fullmatch(r"[A-F0-9]{32}", normalized):
        return None
    return hashlib.sha256(normalized.encode("ascii")).hexdigest()


def mail_settings():
    host = os.environ.get("SAVIA_SMTP_HOST")
    sender = os.environ.get("SAVIA_SMTP_FROM")
    public_url = os.environ.get("SAVIA_PUBLIC_URL", "").rstrip("/")
    if not host or not sender or not public_url:
        return None
    parsed = urlsplit(public_url)
    local = os.environ.get("SAVIA_INSECURE_LOCAL") == "1" and parsed.hostname in (
        "localhost",
        "127.0.0.1",
    )
    if (
        (parsed.scheme != "https" and not (local and parsed.scheme == "http"))
        or not parsed.netloc
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username
    ):
        raise RuntimeError("SAVIA_PUBLIC_URL debe ser el origen HTTPS de SAVIA.")
    return host, sender, public_url


def send_mail(recipient, subject, content):
    settings = mail_settings()
    if not settings:
        return False
    host, sender, _ = settings
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(content)
    context = ssl.create_default_context()
    use_ssl = os.environ.get("SAVIA_SMTP_SSL") == "1"
    port = int(os.environ.get("SAVIA_SMTP_PORT", "465" if use_ssl else "587"))
    client = (
        smtplib.SMTP_SSL(host, port, timeout=10, context=context)
        if use_ssl
        else smtplib.SMTP(host, port, timeout=10)
    )
    with client as smtp:
        if not use_ssl:
            smtp.starttls(context=context)
        username = os.environ.get("SAVIA_SMTP_USER")
        if username:
            smtp.login(username, os.environ["SAVIA_SMTP_PASSWORD"])
        smtp.send_message(message)
    return True
