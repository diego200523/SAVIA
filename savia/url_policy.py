"""Validación de enlaces de contenido académico sin realizar solicitudes externas."""

import ipaddress
import re
from urllib.parse import urlsplit


def web_url(raw):
    if not isinstance(raw, str) or not raw or len(raw) > 20000:
        return False
    if re.search(r"[\s\x00-\x1f\x7f\\]", raw):
        return False
    try:
        parts = urlsplit(raw)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
        ):
            return False
        if parts.port is not None and not 1 <= parts.port <= 65535:
            return False
        host = parts.hostname
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            labels = host.rstrip(".").encode("idna").decode("ascii").split(".")
            return len(host) <= 253 and all(
                re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                for label in labels
            )
    except (ValueError, UnicodeError):
        return False
