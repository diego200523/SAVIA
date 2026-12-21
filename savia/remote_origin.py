"""Punto de entrada HTTPS para un túnel de acceso remoto de SAVIA."""

import base64
import binascii
import hashlib
import hmac
import os
from urllib.parse import urlsplit

from app import app

# El túnel termina TLS y Waitress recibe la conexión exclusivamente en loopback.
# Los usuarios conservan la autenticación habitual de SAVIA.
os.environ.pop("SAVIA_INSECURE_LOCAL", None)


def build_remote_application(application, public_host, access_digest):
    if not public_host or "." not in public_host or "/" in public_host:
        raise ValueError("Configura el dominio HTTPS asignado al túnel.")
    if access_digest is not None and (
        len(access_digest) != 64
        or any(char not in "0123456789abcdef" for char in access_digest)
    ):
        raise ValueError("Configura la huella de la clave de acceso remoto.")

    def protected_application(environ, start_response):
        scheme = environ.get("wsgi.url_scheme")
        host = environ.get("HTTP_HOST", "")
        if scheme != "https" or host.lower() not in (
            public_host.lower(),
            public_host.lower() + ":443",
        ):
            start_response(
                "403 Forbidden",
                [
                    ("Content-Type", "text/plain; charset=utf-8"),
                    ("Cache-Control", "no-store"),
                ],
            )
            return ["Abre SAVIA mediante el enlace HTTPS autorizado.".encode("utf-8")]

        if access_digest is not None:
            encoded = environ.get("HTTP_AUTHORIZATION", "")
            authorized = False
            if encoded.startswith("Basic ") and len(encoded) <= 1024:
                try:
                    credentials = base64.b64decode(encoded[6:], validate=True)
                    supplied = hashlib.sha256(credentials).hexdigest()
                    authorized = hmac.compare_digest(supplied, access_digest)
                except (binascii.Error, ValueError):
                    pass
            if not authorized:
                start_response(
                    "401 Unauthorized",
                    [
                        ("Content-Type", "text/plain; charset=utf-8"),
                        (
                            "WWW-Authenticate",
                            'Basic realm="Acceso privado SAVIA", charset="UTF-8"',
                        ),
                        ("Cache-Control", "no-store"),
                        ("Strict-Transport-Security", "max-age=31536000"),
                    ],
                )
                return ["Introduce la clave de acceso remoto de SAVIA.".encode("utf-8")]

        environ.pop("HTTP_AUTHORIZATION", None)

        def private_response(status, headers, exc_info=None):
            # Evitar caché compartida incluso para la interfaz de acceso remoto.
            headers = [
                (key, value) for key, value in headers if key.lower() != "cache-control"
            ]
            headers.append(("Cache-Control", "no-store, private"))
            return start_response(status, headers, exc_info)

        return application(environ, private_response)

    return protected_application


def configure():
    url = os.environ.get("SAVIA_PUBLIC_URL", "")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.port not in (None, 443)
    ):
        raise RuntimeError("SAVIA_PUBLIC_URL debe contener el origen HTTPS autorizado.")
    access_digest = os.environ.get("SAVIA_REMOTE_ACCESS_SHA256")
    if not access_digest and os.environ.get("SAVIA_REMOTE_PUBLIC") != "1":
        raise RuntimeError("Configura una clave privada para el acceso remoto.")
    return build_remote_application(app, parsed.hostname, access_digest or None)


application = configure()


if __name__ == "__main__":
    from waitress import serve

    serve(
        application,
        listen="127.0.0.1:4001",
        trusted_proxy="127.0.0.1",
        trusted_proxy_count=1,
        trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"},
        clear_untrusted_proxy_headers=True,
        max_request_body_size=6291456,
        max_request_header_size=16384,
        channel_timeout=60,
    )
