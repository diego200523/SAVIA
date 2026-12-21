import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from functools import wraps
from threading import BoundedSemaphore

import pyodbc
from cryptography.fernet import InvalidToken
from flask import Flask, abort, g, jsonify, render_template, request, send_file
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException

from database import connection, one, rows
from file_security import (
    BASE_QUOTA_BYTES,
    MAX_PDF_BYTES,
    MAX_STUDENT_FILES,
    PDFRejected,
    ScanUnavailable,
    pdf_filename,
    verify_pdf,
)
from identity import (
    mail_settings,
    mfa_cipher,
    new_totp_secret,
    recovery_code,
    recovery_digest,
    send_mail,
    totp_counter,
    totp_qr,
)
from url_policy import web_url
from observability import (
    alerts as security_alerts,
    last_backup,
    metrics as security_metrics,
    record_request,
)

ADMIN = ("ADMINISTRATIVO", "SUPERADMIN")
ROLES = ("ESTUDIANTE", "DOCENTE", *ADMIN)
COOKIE = "savia_sid"
PUBLIC_USER = (
    "id, full_name, email, role, status, department, created_at, email_verified_at"
)
SUBMISSION = "id, assignment_id, student_id, content, attachment_url, score, feedback, submitted_at, graded_at, file_name, file_size, file_scan_status"
JSON_LIMIT = 64 * 1024
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


class JsonProvider(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, datetime):
            return value.isoformat(timespec="seconds") + "Z"
        if isinstance(value, date):
            return value.isoformat()
        return DefaultJSONProvider.default(value)


app = Flask(__name__)
app.json = JsonProvider(app)
app.config.update(
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    MAX_FORM_MEMORY_SIZE=128 * 1024,
    MAX_FORM_PARTS=10,
)
mail_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="savia-mail")
mail_capacity = BoundedSemaphore(100)


def db():
    if "db" not in g:
        settings = os.environ.get("SAVIA_SQL_CONNECTION")
        if not settings:
            abort(503, "Falta configurar SQL Server.")
        g.db = pyodbc.connect(settings, timeout=5)
        g.db.execute("SET XACT_ABORT ON")
    return g.db


@app.teardown_request
def close_connection(_error):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@app.before_request
def begin_request_metrics():
    g.started_at = time.perf_counter()


@app.after_request
def finish_request(response):
    if "db" in g:
        if response.status_code < 400:
            g.db.commit()
        else:
            g.db.rollback()
    if response.status_code < 400:
        for recipient, subject, content in g.get("mail", []):
            if mail_capacity.acquire(blocking=False):
                mail_executor.submit(deliver_mail, recipient, subject, content)
            else:
                app.logger.warning("Cola de correo de identidad temporalmente llena.")
    response.headers.setdefault("Content-Security-Policy", CSP)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, private"
        route = request.url_rule.rule if request.url_rule else "unmatched"
        duration = (
            time.perf_counter() - g.get("started_at", time.perf_counter())
        ) * 1000
        try:
            generated = record_request(
                route, request.method, response.status_code, duration
            )
            recipient = os.environ.get("SAVIA_SECURITY_ALERT_EMAIL")
            if recipient:
                for severity, description in generated:
                    if severity == "CRITICA" and mail_capacity.acquire(blocking=False):
                        mail_executor.submit(
                            deliver_mail,
                            recipient,
                            "SAVIA · Alerta crítica",
                            description,
                        )
        except Exception:
            app.logger.warning(
                "Métricas indisponibles para %s %s (%s)",
                request.method,
                route,
                response.status_code,
            )
    if secure_cookie():
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    messages = {
        413: "La solicitud supera el tamaño permitido.",
        415: "El formato de la solicitud no es compatible.",
        405: "La operación no está disponible para este método.",
    }
    description = (
        messages.get(error.code, error.description)
        if error.description == type(error).description
        else error.description
    )
    response = jsonify(error=description)
    response.status_code = error.code
    if error.code == 429:
        response.headers["Retry-After"] = str(
            getattr(error, "retry_after", None) or 600
        )
    return response


@app.errorhandler(pyodbc.Error)
def sql_error(error):
    if "db" in g:
        g.db.rollback()
    if isinstance(error, pyodbc.IntegrityError):
        return jsonify(
            error="El registro ya existe o entra en conflicto con datos relacionados."
        ), 409
    app.logger.warning(
        "Error de SQL Server (%s)", error.args[0] if error.args else "sin código"
    )
    return jsonify(error="No se pudo completar la operación con SQL Server."), 503


@app.errorhandler(Exception)
def unexpected_error(error):
    app.logger.error("Error inesperado (%s)", type(error).__name__)
    return jsonify(error="No se pudo completar la operación. Intenta nuevamente."), 500


def secure_cookie():
    return os.environ.get("SAVIA_INSECURE_LOCAL") != "1"


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password):
    salt = secrets.token_hex(16)
    return f"scrypt${salt}${password_key(password, salt)}"


def password_key(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=64
    ).hex()


def check_password(password, stored):
    parts = stored.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    return hmac.compare_digest(password_key(password, parts[1]), parts[2])


def body():
    if not request.is_json:
        abort(415, "Envía datos JSON.")
    request.max_content_length = JSON_LIMIT

    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Campo duplicado.")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise ValueError("Número no válido.")

    try:
        values = json.loads(
            request.get_data(cache=False),
            object_pairs_hook=unique_fields,
            parse_constant=invalid_constant,
        )
    except (ValueError, UnicodeError, RecursionError):
        abort(400, "Envía datos JSON válidos, sin campos duplicados.")
    if not isinstance(values, dict):
        abort(400, "Envía un objeto JSON.")
    return values


def field(values, key, limit, required=True):
    value = values.get(key, "")
    if (
        not isinstance(value, str)
        or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value)
        or len(value.strip()) > limit
        or (required and not value.strip())
    ):
        abort(400, f"Revisa el campo {key}.")
    return value.strip()


def number(values, key, default=None, minimum=1, maximum=2147483647, integer=True):
    value = values.get(key, default)
    if (
        type(value) not in ((int,) if integer else (int, float))
        or not minimum <= value <= maximum
    ):
        abort(400, f"Revisa el campo {key}.")
    return value


def choice(values, key, options, default=None):
    value = values.get(key, default)
    if value not in options:
        abort(400, f"Revisa el campo {key}.")
    return value


def valid_email(values):
    value = field(values, "email", 160).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        abort(400, "Ingresa un correo válido.")
    return value


def new_password(values):
    value = values.get("password")
    if not isinstance(value, str) or not 12 <= len(value) <= 128:
        abort(400, "La contraseña nueva debe tener entre 12 y 128 caracteres.")
    return value


def audit(action, kind, target=None, actor=None, **details):
    actor = actor or g.get("user") or {}
    db().execute(
        """INSERT INTO audit_logs (actor_id,actor_email,actor_role,action,target_type,target_id,ip_address,details_json)
           VALUES (?,?,?,?,?,?,?,?)""",
        actor.get("id"),
        actor.get("email", ""),
        actor.get("role", "ANONIMO"),
        action,
        kind,
        str(target) if target is not None else None,
        (request.remote_addr or "")[:64],
        json.dumps(details),
    )


def require_recent_auth():
    if not g.get("recent_auth"):
        abort(428, "Vuelve a confirmar tu identidad para continuar.")


def authenticated(*roles, recent=False):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            token = request.cookies.get(COOKIE, "")
            if len(token) != 43:
                abort(401, "Inicia sesión para continuar.")
            session = one(
                db(),
                """SELECT s.id AS session_id,s.csrf_token,u.id,u.full_name,u.email,
                u.role,u.status,u.department,u.created_at,u.email_verified_at,
                IIF(m.user_id IS NULL,0,1) AS mfa_enabled,
                IIF(s.mfa_verified_at IS NULL,0,1) AS mfa_verified,
                IIF(s.reauthenticated_at>DATEADD(minute,-5,SYSUTCDATETIME()),1,0) AS recent_auth
                FROM sessions s JOIN users u ON u.id=s.user_id
                LEFT JOIN mfa_credentials m ON m.user_id=u.id
                WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>SYSUTCDATETIME()
                AND s.last_seen_at>DATEADD(minute,CASE WHEN u.role IN ('ADMINISTRATIVO','SUPERADMIN') THEN -15 ELSE -30 END,SYSUTCDATETIME())
                AND u.status='ACTIVE'""",
                token_hash(token),
            )
            if not session:
                abort(401, "La sesión expiró. Inicia sesión de nuevo.")
            g.session_id = session.pop("session_id")
            g.csrf = session.pop("csrf_token")
            g.recent_auth = session.pop("recent_auth")
            mfa_verified = session.pop("mfa_verified")
            if (
                session["role"] in ADMIN or session["mfa_enabled"]
            ) and not mfa_verified:
                abort(
                    401,
                    "Vuelve a iniciar sesión para habilitar la verificación en dos pasos.",
                )
            g.user = session
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                if not hmac.compare_digest(
                    request.headers.get("X-SAVIA-CSRF", "").encode(), g.csrf.encode()
                ):
                    abort(403, "La validación de la sesión falló.")
            if roles and g.user["role"] not in roles:
                abort(403, "No tienes permiso para esta acción.")
            if (
                request.method not in ("GET", "HEAD", "OPTIONS")
                and request.endpoint != "logout"
            ):
                reserve_operations(
                    (f"api-user:{g.user['id']}", 120),
                    (f"api-ip:{request.remote_addr}", 300),
                )
            if recent:
                require_recent_auth()
            result = view(*args, **kwargs)
            db().execute(
                """UPDATE sessions SET last_seen_at=SYSUTCDATETIME()
                WHERE id=? AND revoked_at IS NULL AND last_seen_at<DATEADD(minute,-1,SYSUTCDATETIME())""",
                g.session_id,
            )
            return result

        return wrapped

    return decorate


def login_limit(key, limit):
    key = token_hash(key)
    record = one(
        db(),
        """SELECT attempts, IIF(expires_at<=SYSUTCDATETIME(),1,0) AS expired
        FROM login_limits WITH (UPDLOCK,HOLDLOCK) WHERE rate_key=?""",
        key,
    )
    if record and not record["expired"] and record["attempts"] >= limit:
        return False
    if not record:
        db().execute(
            "INSERT INTO login_limits VALUES (?,1,DATEADD(minute,10,SYSUTCDATETIME()))",
            key,
        )
    elif record["expired"]:
        db().execute(
            "UPDATE login_limits SET attempts=1,expires_at=DATEADD(minute,10,SYSUTCDATETIME()) WHERE rate_key=?",
            key,
        )
    else:
        db().execute(
            "UPDATE login_limits SET attempts=attempts+1 WHERE rate_key=?", key
        )
    return True


def reserve_operations(*limits):
    allowed = True
    ordered = sorted((token_hash(key), maximum) for key, maximum in limits)
    with connection() as rate_db:
        for key, maximum in ordered:
            record = one(
                rate_db,
                """SELECT attempts,IIF(expires_at<=SYSUTCDATETIME(),1,0) AS expired
                FROM operation_limits WITH (UPDLOCK,HOLDLOCK) WHERE rate_key=?""",
                key,
            )
            if record and not record["expired"] and record["attempts"] >= maximum:
                allowed = False
            elif not record:
                rate_db.execute(
                    "INSERT INTO operation_limits VALUES (?,1,DATEADD(minute,10,SYSUTCDATETIME()))",
                    key,
                )
            elif record["expired"]:
                rate_db.execute(
                    "UPDATE operation_limits SET attempts=1,expires_at=DATEADD(minute,10,SYSUTCDATETIME()) WHERE rate_key=?",
                    key,
                )
            else:
                rate_db.execute(
                    "UPDATE operation_limits SET attempts=attempts+1 WHERE rate_key=?",
                    key,
                )
    if not allowed:
        abort(
            429,
            "Has alcanzado el límite temporal de operaciones. Intenta nuevamente en unos minutos.",
        )


def processing_lock(resource):
    record = one(
        db(),
        """DECLARE @result int;
        EXEC @result=sp_getapplock @Resource=?, @LockMode='Exclusive', @LockOwner='Transaction', @LockTimeout=0;
        SELECT @result AS result;""",
        resource,
    )
    if record["result"] < 0:
        abort(
            429,
            "Hay otra operación en curso. Intenta nuevamente en unos instantes.",
            retry_after=5,
        )


def validate_write_session():
    user = one(
        db(),
        "SELECT id FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=? AND role=? AND status='ACTIVE'",
        g.user["id"],
        g.user["role"],
    )
    session = one(
        db(),
        """SELECT id FROM sessions WITH (UPDLOCK,HOLDLOCK)
        WHERE id=? AND user_id=? AND token_hash=? AND revoked_at IS NULL AND expires_at>SYSUTCDATETIME()
        AND last_seen_at>DATEADD(minute,CASE WHEN ? IN ('ADMINISTRATIVO','SUPERADMIN') THEN -15 ELSE -30 END,SYSUTCDATETIME())""",
        g.session_id,
        g.user["id"],
        token_hash(request.cookies.get(COOKIE, "")),
        g.user["role"],
    )
    if not user or not session:
        abort(401, "La sesión cambió o expiró. Inicia sesión nuevamente.")


def queue_mail(recipient, subject, content):
    g.setdefault("mail", []).append((recipient, subject, content))


def deliver_mail(recipient, subject, content):
    try:
        send_mail(recipient, subject, content)
    except Exception:
        app.logger.warning("No se pudo entregar un correo de identidad.")
    finally:
        mail_capacity.release()


def account_notice(user, message):
    db().execute(
        "INSERT INTO account_notifications (user_id,message) VALUES (?,?)",
        user["id"],
        message,
    )
    if user.get("email_verified_at"):
        queue_mail(
            user["email"],
            "SAVIA · Seguridad de tu cuenta",
            message
            + "\nSi no reconoces esta acción, contacta a Administración Académica.",
        )


def fail_limited(key, limit):
    if not login_limit(key, limit):
        db().commit()
        abort(429, "Demasiados intentos. Espera unos minutos.")


def identity_factor(user_id, code, allow_recovery=True):
    credential = one(
        db(),
        "SELECT secret_cipher,last_counter FROM mfa_credentials WITH (UPDLOCK,HOLDLOCK) WHERE user_id=?",
        user_id,
    )
    if not credential:
        return None
    try:
        secret = (
            mfa_cipher()
            .decrypt(credential["secret_cipher"].encode("ascii"))
            .decode("ascii")
        )
    except (InvalidToken, RuntimeError, ValueError):
        abort(
            503,
            "No se pudo validar la verificación en dos pasos. Contacta a Administración.",
        )
    counter = totp_counter(secret, code, credential["last_counter"])
    if counter is not None:
        db().execute(
            "UPDATE mfa_credentials SET last_counter=? WHERE user_id=?",
            counter,
            user_id,
        )
        return "TOTP"
    digest = recovery_digest(code) if allow_recovery else None
    if (
        digest
        and db()
        .execute(
            """UPDATE mfa_recovery_codes SET used_at=SYSUTCDATETIME()
            WHERE user_id=? AND code_hash=? AND used_at IS NULL""",
            user_id,
            digest,
        )
        .rowcount
    ):
        return "RECOVERY"
    return None


def issue_recovery_codes(user_id):
    db().execute("DELETE FROM mfa_recovery_codes WHERE user_id=?", user_id)
    codes = [recovery_code() for _ in range(10)]
    for code in codes:
        db().execute(
            "INSERT INTO mfa_recovery_codes (user_id,code_hash) VALUES (?,?)",
            user_id,
            recovery_digest(code),
        )
    return codes


def cookie_response(user, token, csrf, **extra):
    response = jsonify(user=user, csrfToken=csrf, **extra)
    response.set_cookie(
        COOKIE,
        token,
        max_age=28800,
        httponly=True,
        secure=secure_cookie(),
        samesite="Lax",
    )
    return response


def rotate_session():
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    changed = (
        db()
        .execute(
            """UPDATE sessions SET token_hash=?,csrf_token=?,reauthenticated_at=SYSUTCDATETIME()
        WHERE id=? AND token_hash=? AND revoked_at IS NULL""",
            token_hash(token),
            csrf,
            g.session_id,
            token_hash(request.cookies.get(COOKIE, "")),
        )
        .rowcount
    )
    if not changed:
        abort(401, "La sesión cambió. Ingresa nuevamente.")
    return token, csrf


def issue_session(user, mfa_verified=False, **extra):
    current = one(
        db(),
        f"SELECT {PUBLIC_USER} FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        user["id"],
    )
    if not current or current["status"] != "ACTIVE":
        abort(401, "Credenciales inválidas.")
    current["mfa_enabled"] = bool(
        one(db(), "SELECT user_id FROM mfa_credentials WHERE user_id=?", user["id"])
    )
    if (current["role"] in ADMIN or current["mfa_enabled"]) and not mfa_verified:
        abort(401, "Se requiere verificación en dos pasos.")
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    db().execute(
        """INSERT INTO sessions (user_id,token_hash,csrf_token,ip_address,user_agent,expires_at,mfa_verified_at,reauthenticated_at)
        VALUES (?,?,?,?,?,DATEADD(hour,8,SYSUTCDATETIME()),CASE WHEN ?=1 THEN SYSUTCDATETIME() ELSE NULL END,SYSUTCDATETIME())""",
        current["id"],
        token_hash(token),
        csrf,
        (request.remote_addr or "")[:64],
        request.headers.get("User-Agent", "")[:180],
        int(mfa_verified),
    )
    limit = 3 if current["role"] in ADMIN else 5
    db().execute(
        """WITH ranked AS (
            SELECT id,ROW_NUMBER() OVER (ORDER BY created_at DESC,id DESC) AS position FROM sessions
            WHERE user_id=? AND revoked_at IS NULL AND expires_at>SYSUTCDATETIME()
        ) UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE id IN (SELECT id FROM ranked WHERE position>?)""",
        current["id"],
        limit,
    )
    audit("AUTH_LOGIN_SUCCESS", "USER", current["id"], actor=current)
    return cookie_response(current, token, csrf, **extra)


def begin_mfa(user, replace=False):
    try:
        cipher = mfa_cipher()
    except (RuntimeError, ValueError):
        abort(
            503,
            "La verificación en dos pasos aún no está configurada. Contacta a Administración.",
        )
    credential = one(
        db(), "SELECT user_id FROM mfa_credentials WHERE user_id=?", user["id"]
    )
    secret = new_totp_secret() if replace or not credential else None
    challenge = secrets.token_urlsafe(32)
    db().execute("DELETE FROM auth_challenges WHERE expires_at<=SYSUTCDATETIME()")
    db().execute(
        """INSERT INTO auth_challenges (token_hash,user_id,purpose,secret_cipher,expires_at)
        VALUES (?,?,?,?,DATEADD(minute,5,SYSUTCDATETIME()))""",
        token_hash(challenge),
        user["id"],
        "REPLACE" if replace else "ENROLL" if secret else "MFA",
        cipher.encrypt(secret.encode("ascii")).decode("ascii") if secret else None,
    )
    return {
        "mfaRequired": True,
        "challenge": challenge,
        "enrollmentRequired": bool(secret),
        "setupKey": secret,
        "setupQr": totp_qr(secret, user["email"]) if secret else None,
        "email": user["email"],
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    one(db(), "SELECT 1 AS ready")
    return {"ok": True, "service": "SAVIA"}


@app.post("/api/auth/login")
def login():
    values = body()
    email = valid_email(values)
    password = values.get("password")
    if not isinstance(password, str) or not 1 <= len(password) <= 128:
        abort(400, "Ingresa una contraseña válida.")
    if not login_limit("ip:" + str(request.remote_addr), 50) or not login_limit(
        "email:" + email, 12
    ):
        db().commit()
        abort(429, "Demasiados intentos. Espera unos minutos.")
    user = one(
        db(), f"SELECT {PUBLIC_USER},password_hash FROM users WHERE email=?", email
    )
    stored = (
        user.pop("password_hash") if user else "scrypt$" + "0" * 32 + "$" + "0" * 128
    )
    valid = check_password(password, stored)
    if not user or not valid or user["status"] != "ACTIVE":
        audit("AUTH_LOGIN_FAILED", "USER", actor=user)
        db().commit()
        abort(401, "Credenciales inválidas.")
    if user["role"] in ADMIN or one(
        db(), "SELECT user_id FROM mfa_credentials WHERE user_id=?", user["id"]
    ):
        return begin_mfa(user)
    return issue_session(user)


@app.post("/api/auth/mfa/verify")
def verify_mfa():
    values = body()
    token = values.get("challenge")
    code = values.get("code")
    if (
        not isinstance(token, str)
        or len(token) != 43
        or not isinstance(code, str)
        or len(code) > 48
    ):
        abort(400, "Revisa el código de verificación.")
    fail_limited("mfa-ip:" + str(request.remote_addr), 60)
    challenge = one(
        db(),
        """SELECT user_id,purpose,secret_cipher,attempts FROM auth_challenges WITH (UPDLOCK,HOLDLOCK)
        WHERE token_hash=? AND used_at IS NULL AND expires_at>SYSUTCDATETIME()""",
        token_hash(token),
    )
    if not challenge or challenge["attempts"] >= 6:
        db().commit()
        abort(401, "La verificación expiró. Inicia sesión nuevamente.")
    user = one(
        db(),
        f"SELECT {PUBLIC_USER} FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        challenge["user_id"],
    )
    if not user or user["status"] != "ACTIVE":
        abort(401, "La verificación expiró. Inicia sesión nuevamente.")
    fail_limited("mfa-user:" + str(user["id"]), 12)
    replacement = challenge["purpose"] == "REPLACE"
    enrollment = challenge["purpose"] == "ENROLL" or replacement
    codes = None
    if enrollment:
        secret = (
            mfa_cipher()
            .decrypt(challenge["secret_cipher"].encode("ascii"))
            .decode("ascii")
        )
        counter = totp_counter(secret, code)
        existing = one(
            db(),
            "SELECT user_id FROM mfa_credentials WITH (UPDLOCK,HOLDLOCK) WHERE user_id=?",
            user["id"],
        )
        if bool(existing) != replacement:
            abort(401, "La verificación expiró. Inicia sesión nuevamente.")
        valid = counter is not None
        if valid:
            if replacement:
                db().execute(
                    "UPDATE mfa_credentials SET secret_cipher=?,last_counter=?,enabled_at=SYSUTCDATETIME() WHERE user_id=?",
                    challenge["secret_cipher"],
                    counter,
                    user["id"],
                )
            else:
                db().execute(
                    "INSERT INTO mfa_credentials (user_id,secret_cipher,last_counter) VALUES (?,?,?)",
                    user["id"],
                    challenge["secret_cipher"],
                    counter,
                )
            codes = issue_recovery_codes(user["id"])
            db().execute(
                "UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE user_id=? AND revoked_at IS NULL",
                user["id"],
            )
            account_notice(
                user,
                "Se reemplazó tu aplicación de autenticación."
                if replacement
                else "Se habilitó la verificación en dos pasos.",
            )
            audit(
                "MFA_REPLACED" if replacement else "MFA_ENABLED",
                "USER",
                user["id"],
                actor=user,
            )
    else:
        factor = identity_factor(user["id"], code)
        valid = bool(factor)
        if factor == "RECOVERY":
            account_notice(
                user, "Se utilizó un código de respaldo para iniciar sesión."
            )
            audit("MFA_RECOVERY_USED", "USER", user["id"], actor=user)
    if not valid:
        db().execute(
            "UPDATE auth_challenges SET attempts=attempts+1 WHERE token_hash=?",
            token_hash(token),
        )
        audit("MFA_FAILED", "USER", user["id"], actor=user)
        db().commit()
        if challenge["attempts"] >= 5:
            abort(
                401,
                "Se agotaron los intentos. Vuelve al inicio de sesión para obtener una clave nueva.",
            )
        abort(400, "Código inválido o ya utilizado. Intenta con un código nuevo.")
    db().execute(
        "UPDATE auth_challenges SET used_at=SYSUTCDATETIME() WHERE user_id=? AND used_at IS NULL",
        user["id"],
    )
    return issue_session(user, True, **({"recoveryCodes": codes} if codes else {}))


@app.get("/api/auth/me")
@authenticated()
def me():
    return {"user": g.user, "csrfToken": g.csrf}


@app.post("/api/auth/reauth")
@authenticated()
def reauthenticate():
    values = body()
    password = values.get("password")
    fail_limited("reauth:" + str(g.user["id"]), 12)
    stored = one(
        db(),
        "SELECT password_hash FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        g.user["id"],
    )
    if (
        not isinstance(password, str)
        or len(password) > 128
        or not check_password(password, stored["password_hash"])
    ):
        audit("REAUTH_FAILED", "SESSION", g.session_id)
        db().commit()
        abort(400, "No se pudo confirmar tu identidad.")
    if g.user["mfa_enabled"] and not identity_factor(
        g.user["id"], values.get("code"), allow_recovery=False
    ):
        audit("REAUTH_FAILED", "SESSION", g.session_id)
        db().commit()
        abort(400, "Ingresa un código nuevo de tu aplicación de autenticación.")
    token, csrf = rotate_session()
    audit("SESSION_REAUTHENTICATED", "SESSION", g.session_id)
    return cookie_response(g.user, token, csrf)


@app.post("/api/auth/mfa/recovery-codes")
@authenticated(recent=True)
def regenerate_recovery_codes():
    if not g.user["mfa_enabled"]:
        abort(400, "La cuenta no tiene verificación en dos pasos.")
    codes = issue_recovery_codes(g.user["id"])
    account_notice(
        g.user,
        "Se generaron nuevos códigos de respaldo. Los anteriores se invalidaron.",
    )
    audit("MFA_RECOVERY_REGENERATED", "USER", g.user["id"])
    return {"recoveryCodes": codes}


@app.post("/api/auth/mfa/replace")
@authenticated()
def replace_mfa():
    values = body()
    if not g.user["mfa_enabled"]:
        abort(400, "La cuenta no tiene verificación en dos pasos.")
    fail_limited("mfa-replace:" + str(g.user["id"]), 6)
    password = values.get("currentPassword")
    stored = one(
        db(),
        "SELECT password_hash FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        g.user["id"],
    )
    if (
        not isinstance(password, str)
        or len(password) > 128
        or not check_password(password, stored["password_hash"])
        or not identity_factor(g.user["id"], values.get("code"))
    ):
        audit("MFA_REPLACE_FAILED", "USER", g.user["id"])
        db().commit()
        abort(
            400,
            "Confirma tu contraseña y un código de autenticación o respaldo válido.",
        )
    return begin_mfa(g.user, replace=True)


def require_mail():
    try:
        settings = mail_settings()
    except (RuntimeError, ValueError):
        settings = None
    if not settings:
        abort(
            503,
            "El correo de SAVIA aún no está habilitado. Contacta a Administración Académica.",
        )
    return settings


def make_email_token(user, purpose, minutes):
    _, _, origin = require_mail()
    token = secrets.token_urlsafe(32)
    db().execute("DELETE FROM email_tokens WHERE expires_at<=SYSUTCDATETIME()")
    db().execute(
        "UPDATE email_tokens SET used_at=SYSUTCDATETIME() WHERE user_id=? AND purpose=? AND used_at IS NULL",
        user["id"],
        purpose,
    )
    db().execute(
        """INSERT INTO email_tokens (token_hash,user_id,email,purpose,expires_at)
        VALUES (?,?,?,?,DATEADD(minute,?,SYSUTCDATETIME()))""",
        token_hash(token),
        user["id"],
        user["email"],
        purpose,
        minutes,
    )
    link = origin + "/#" + purpose.lower() + "=" + token
    if purpose == "VERIFY":
        queue_mail(
            user["email"],
            "SAVIA · Verifica tu correo",
            "Confirma tu correo institucional desde este enlace (válido durante 30 minutos):\n"
            + link,
        )
    else:
        queue_mail(
            user["email"],
            "SAVIA · Recuperación de contraseña",
            "Si solicitaste recuperar tu cuenta, abre este enlace (válido durante 20 minutos):\n"
            + link,
        )


def email_token(values, purpose):
    token = values.get("token")
    if not isinstance(token, str) or len(token) != 43:
        db().commit()
        abort(400, "El enlace no es válido o expiró.")
    record = one(
        db(),
        """SELECT t.user_id,t.email FROM email_tokens t WITH (UPDLOCK,HOLDLOCK)
        JOIN users u ON u.id=t.user_id AND u.email=t.email AND u.status='ACTIVE'
        WHERE t.token_hash=? AND t.purpose=? AND t.used_at IS NULL AND t.expires_at>SYSUTCDATETIME()""",
        token_hash(token),
        purpose,
    )
    if not record:
        db().commit()
        abort(400, "El enlace no es válido o expiró.")
    return record


@app.post("/api/auth/email/request")
@authenticated()
def request_verification():
    require_mail()
    fail_limited("verify:" + str(g.user["id"]), 3)
    if not g.user["email_verified_at"]:
        make_email_token(g.user, "VERIFY", 30)
        audit("EMAIL_VERIFICATION_REQUESTED", "USER", g.user["id"])
    return {"ok": True}


@app.post("/api/auth/email/confirm")
def confirm_email():
    values = body()
    fail_limited("email-confirm:" + str(request.remote_addr), 30)
    record = email_token(values, "VERIFY")
    user = one(
        db(),
        f"SELECT {PUBLIC_USER} FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        record["user_id"],
    )
    db().execute(
        "UPDATE users SET email_verified_at=SYSUTCDATETIME() WHERE id=?", user["id"]
    )
    db().execute(
        "UPDATE email_tokens SET used_at=SYSUTCDATETIME() WHERE user_id=? AND purpose='VERIFY' AND used_at IS NULL",
        user["id"],
    )
    account_notice(user, "Se verificó tu correo institucional.")
    audit("EMAIL_VERIFIED", "USER", user["id"], actor=user)
    return {"ok": True}


@app.post("/api/auth/reset/request")
def request_reset():
    require_mail()
    values = body()
    email = valid_email(values)
    fail_limited("reset-ip:" + str(request.remote_addr), 20)
    allowed = login_limit("reset-email:" + email, 3)
    if allowed:
        user = one(
            db(),
            f"SELECT {PUBLIC_USER} FROM users WHERE email=? AND status='ACTIVE' AND email_verified_at IS NOT NULL",
            email,
        )
        if user:
            make_email_token(user, "RESET", 20)
            audit("PASSWORD_RESET_REQUESTED", "USER", user["id"], actor=user)
    return {"ok": True}


@app.post("/api/auth/reset/confirm")
def confirm_reset():
    values = body()
    fail_limited("reset-confirm-ip:" + str(request.remote_addr), 30)
    record = email_token(values, "RESET")
    password = new_password(values)
    user = one(
        db(),
        f"SELECT {PUBLIC_USER} FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        record["user_id"],
    )
    fail_limited("reset-confirm:" + str(user["id"]), 8)
    enrolled = one(
        db(), "SELECT user_id FROM mfa_credentials WHERE user_id=?", user["id"]
    )
    if user["role"] in ADMIN and not enrolled:
        abort(
            403,
            "La recuperación de una cuenta privilegiada sin MFA requiere verificación institucional.",
        )
    if enrolled and not identity_factor(user["id"], values.get("code")):
        db().commit()
        abort(400, "La cuenta requiere un código válido de autenticación o respaldo.")
    db().execute(
        "UPDATE users SET password_hash=?,updated_at=SYSUTCDATETIME() WHERE id=?",
        hash_password(password),
        user["id"],
    )
    db().execute(
        "UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE user_id=? AND revoked_at IS NULL",
        user["id"],
    )
    db().execute(
        "UPDATE auth_challenges SET used_at=SYSUTCDATETIME() WHERE user_id=? AND used_at IS NULL",
        user["id"],
    )
    db().execute(
        "UPDATE email_tokens SET used_at=SYSUTCDATETIME() WHERE user_id=? AND purpose='RESET' AND used_at IS NULL",
        user["id"],
    )
    account_notice(
        user, "Tu contraseña se recuperó y se cerraron las sesiones anteriores."
    )
    audit("PASSWORD_RESET_COMPLETED", "USER", user["id"], actor=user)
    return {"ok": True}


@app.get("/api/auth/identity")
@authenticated()
def identity_overview():
    notices = rows(
        db(),
        "SELECT TOP (20) message,created_at FROM account_notifications WHERE user_id=? ORDER BY id DESC",
        g.user["id"],
    )
    recovery = one(
        db(),
        "SELECT COUNT(*) AS remaining FROM mfa_recovery_codes WHERE user_id=? AND used_at IS NULL",
        g.user["id"],
    )
    return {
        "mfaEnabled": bool(g.user["mfa_enabled"]),
        "emailVerified": bool(g.user["email_verified_at"]),
        "recoveryRemaining": recovery["remaining"],
        "notifications": notices,
    }


@app.post("/api/auth/logout")
@authenticated()
def logout():
    db().execute(
        "UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE id=?", g.session_id
    )
    audit("AUTH_LOGOUT", "SESSION", g.session_id)
    response = jsonify(ok=True)
    response.delete_cookie(
        COOKIE, httponly=True, secure=secure_cookie(), samesite="Lax"
    )
    return response


@app.post("/api/auth/change-password")
@authenticated(recent=True)
def change_password():
    values = body()
    current = values.get("currentPassword")
    user = one(
        db(), "SELECT password_hash FROM users WITH (UPDLOCK) WHERE id=?", g.user["id"]
    )
    if (
        not isinstance(current, str)
        or len(current) > 128
        or not check_password(current, user["password_hash"])
    ):
        abort(400, "La contraseña actual no coincide.")
    db().execute(
        "UPDATE users SET password_hash=?,updated_at=SYSUTCDATETIME() WHERE id=?",
        hash_password(new_password(values)),
        g.user["id"],
    )
    db().execute(
        "UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE user_id=? AND id<>? AND revoked_at IS NULL",
        g.user["id"],
        g.session_id,
    )
    db().execute(
        "UPDATE auth_challenges SET used_at=SYSUTCDATETIME() WHERE user_id=? AND used_at IS NULL",
        g.user["id"],
    )
    db().execute(
        "UPDATE email_tokens SET used_at=SYSUTCDATETIME() WHERE user_id=? AND purpose='RESET' AND used_at IS NULL",
        g.user["id"],
    )
    account_notice(g.user, "Tu contraseña se cambió y se cerraron las demás sesiones.")
    audit("PASSWORD_CHANGED", "USER", g.user["id"])
    token, csrf = rotate_session()
    return cookie_response(g.user, token, csrf, ok=True)


def sessions(all_users=False):
    condition, params = ("", ()) if all_users else (" AND s.user_id=?", (g.user["id"],))
    return rows(
        db(),
        """SELECT s.id,s.user_id,s.ip_address,s.user_agent,s.last_seen_at,s.expires_at,u.full_name
        FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.revoked_at IS NULL
        AND u.status='ACTIVE' AND s.expires_at>SYSUTCDATETIME()
        AND s.last_seen_at>DATEADD(minute,CASE WHEN u.role IN ('ADMINISTRATIVO','SUPERADMIN') THEN -15 ELSE -30 END,SYSUTCDATETIME())
        AND (u.role NOT IN ('ADMINISTRATIVO','SUPERADMIN') OR s.mfa_verified_at IS NOT NULL)"""
        + condition
        + " ORDER BY s.last_seen_at DESC",
        *params,
    )


@app.get("/api/auth/sessions")
@authenticated()
def own_sessions():
    return {"sessions": sessions(), "currentSessionId": g.session_id}


def revoke(session_id, all_users=False):
    condition, params = ("", ()) if all_users else (" AND user_id=?", (g.user["id"],))
    changed = (
        db()
        .execute(
            "UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE id=? AND revoked_at IS NULL"
            + condition,
            session_id,
            *params,
        )
        .rowcount
    )
    if not changed:
        abort(404, "Sesión no encontrada.")
    audit("SESSION_REVOKED", "SESSION", session_id)
    return {"ok": True}


@app.delete("/api/auth/sessions/<int:session_id>")
@authenticated(recent=True)
def revoke_own(session_id):
    return revoke(session_id)


@app.delete("/api/security/sessions/<int:session_id>")
@authenticated("SUPERADMIN", recent=True)
def revoke_admin(session_id):
    return revoke(session_id, True)


@app.get("/api/security/overview")
@authenticated("SUPERADMIN")
def security():
    privileged = rows(
        db(),
        """SELECT u.full_name,u.role,u.email_verified_at,IIF(m.user_id IS NULL,0,1) AS mfa_enabled
        FROM users u LEFT JOIN mfa_credentials m ON m.user_id=u.id
        WHERE u.status='ACTIVE' AND u.role IN ('ADMINISTRATIVO','SUPERADMIN') ORDER BY u.full_name""",
    )
    files = one(
        db(),
        """SELECT COUNT(*) AS total,
        COALESCE(SUM(CASE WHEN file_scan_status='CLEAN' THEN 1 ELSE 0 END),0) AS verified,
        COALESCE(SUM(CASE WHEN file_scan_status='BLOCKED' THEN 1 ELSE 0 END),0) AS blocked,
        COALESCE(SUM(CASE WHEN file_scan_status IS NULL THEN 1 ELSE 0 END),0) AS pending
        FROM submissions WHERE file_data IS NOT NULL""",
    )
    return {
        "activeSessions": sessions(True),
        "auditLogs": rows(
            db(),
            """SELECT TOP (100)
        created_at,action,actor_email,actor_role,target_type FROM audit_logs ORDER BY id DESC""",
        ),
        "privilegedAccounts": privileged,
        "files": files,
        "metrics": {**security_metrics(db()), "backup_age_hours": last_backup()},
        "alerts": security_alerts(db()),
    }


@app.post("/api/security/alerts/<int:alert_id>")
@authenticated("SUPERADMIN", recent=True)
def update_alert(alert_id):
    decision = choice(body(), "decision", ("ACK", "RESOLVE"))
    record = one(
        db(),
        "SELECT id,resolved_at,acknowledged_at FROM security_alerts WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        alert_id,
    )
    if not record:
        abort(404, "Alerta no disponible.")
    if record["resolved_at"]:
        abort(409, "La alerta ya está resuelta.")
    if decision == "ACK":
        if not record["acknowledged_at"]:
            db().execute(
                "UPDATE security_alerts SET acknowledged_at=SYSUTCDATETIME(),acknowledged_by=? WHERE id=?",
                g.user["id"],
                alert_id,
            )
            audit("ALERT_ACKNOWLEDGED", "ALERT", alert_id)
    else:
        db().execute(
            "UPDATE security_alerts SET resolved_at=SYSUTCDATETIME(),resolved_by=? WHERE id=?",
            g.user["id"],
            alert_id,
        )
        audit("ALERT_RESOLVED", "ALERT", alert_id)
    return {"ok": True}


@app.get("/api/security/audit")
@authenticated("SUPERADMIN")
def audit_history():
    query = request.args.get("query", "").strip()
    if len(query) > 120:
        abort(400, "La búsqueda supera el límite de caracteres.")
    try:
        page = max(1, min(int(request.args.get("page", "1")), 10000))
    except ValueError:
        abort(400, "Página inválida.")
    needle = (
        "%"
        + query.replace("~", "~~")
        .replace("%", "~%")
        .replace("_", "~_")
        .replace("[", "~[")
        + "%"
    )
    condition = "WHERE actor_email LIKE ? ESCAPE '~' OR action LIKE ? ESCAPE '~' OR target_type LIKE ? ESCAPE '~'"
    count = one(
        db(),
        f"SELECT COUNT(*) AS total FROM audit_logs {condition}",
        needle,
        needle,
        needle,
    )["total"]
    events = rows(
        db(),
        f"""SELECT created_at,action,actor_email,actor_role,target_type FROM audit_logs
        {condition} ORDER BY id DESC OFFSET ? ROWS FETCH NEXT 50 ROWS ONLY""",
        needle,
        needle,
        needle,
        (page - 1) * 50,
    )
    return {"items": events, "page": page, "total": count}


def scope():
    if g.user["role"] == "DOCENTE":
        return "c.teacher_id=?", (g.user["id"],)
    if g.user["role"] == "ESTUDIANTE":
        return (
            "EXISTS (SELECT 1 FROM enrollments e WHERE e.course_id=c.id AND e.student_id=?)",
            (g.user["id"],),
        )
    return "1=1", ()


def course(course_id, edit=False):
    condition, params = scope()
    write = request.method not in ("GET", "HEAD", "OPTIONS")
    hint = " WITH (HOLDLOCK)" if write else ""
    result = one(
        db(),
        f"""SELECT c.*,u.full_name AS teacher_name FROM courses c{hint} JOIN users u ON u.id=c.teacher_id
        WHERE c.id=? AND ({condition})""",
        course_id,
        *params,
    )
    if not result:
        abort(404, "Curso no disponible.")
    if edit and (g.user["role"] != "DOCENTE" or result["teacher_id"] != g.user["id"]):
        abort(403, "Solo el docente asignado puede editar el contenido o calificar.")
    if write and result["status"] == "ARCHIVED":
        abort(409, "La materia está archivada. Administración puede reactivarla.")
    return result


def course_list():
    condition, params = scope()
    if g.user["role"] == "ESTUDIANTE":
        return rows(
            db(),
            f"""SELECT c.*,u.full_name AS teacher_name,
            progress.total_lessons,progress.completed_lessons
            FROM courses c JOIN users u ON u.id=c.teacher_id
            OUTER APPLY (
                SELECT COUNT(l.id) AS total_lessons,COUNT(p.id) AS completed_lessons
                FROM modules m JOIN lessons l ON l.module_id=m.id
                LEFT JOIN lesson_progress p ON p.lesson_id=l.id AND p.user_id=?
                WHERE m.course_id=c.id
            ) progress WHERE {condition} ORDER BY c.title""",
            g.user["id"],
            *params,
        )
    return rows(
        db(),
        f"""SELECT c.*,u.full_name AS teacher_name FROM courses c
        JOIN users u ON u.id=c.teacher_id WHERE {condition} ORDER BY c.title""",
        *params,
    )


def announcements(limit):
    condition, params = scope()
    return rows(
        db(),
        f"""SELECT TOP (?) a.*,u.full_name AS author_name,c.title AS course_title
        FROM announcements a JOIN users u ON u.id=a.author_id LEFT JOIN courses c ON c.id=a.course_id
        WHERE a.course_id IS NULL OR ({condition}) ORDER BY a.id DESC""",
        limit,
        *params,
    )


def assignments():
    condition, params = scope()
    return rows(
        db(),
        f"""SELECT a.id,a.course_id,a.title,a.due_date,a.max_score,c.title AS course_title
        FROM assignments a JOIN courses c ON c.id=a.course_id WHERE ({condition}) AND c.status='ACTIVE' ORDER BY a.due_date,a.id""",
        *params,
    )


PREFERENCE_KEYS = ("activity_reminders", "recent_notices", "academic_reminders")


def preferences(lock=False):
    hint = " WITH (UPDLOCK,HOLDLOCK)" if lock else ""
    item = one(
        db(),
        f"SELECT activity_reminders,recent_notices,academic_reminders FROM user_preferences{hint} WHERE user_id=?",
        g.user["id"],
    )
    return {key: bool(item[key]) if item else True for key in PREFERENCE_KEYS}


@app.get("/api/auth/preferences")
@authenticated()
def get_preferences():
    return preferences()


@app.patch("/api/auth/preferences")
@authenticated()
def update_preferences():
    values = body()
    if (
        not values
        or not set(values) <= set(PREFERENCE_KEYS)
        or any(type(value) is not bool for value in values.values())
    ):
        abort(400, "Selecciona preferencias válidas.")
    merged = {**preferences(lock=True), **values}
    updates = tuple(merged[key] for key in PREFERENCE_KEYS)
    db().execute(
        """IF EXISTS (SELECT 1 FROM user_preferences WITH (UPDLOCK,HOLDLOCK) WHERE user_id=?)
        UPDATE user_preferences SET activity_reminders=?,recent_notices=?,academic_reminders=? WHERE user_id=?
        ELSE INSERT INTO user_preferences(user_id,activity_reminders,recent_notices,academic_reminders) VALUES (?,?,?,?)""",
        g.user["id"],
        *updates,
        g.user["id"],
        g.user["id"],
        *updates,
    )
    return preferences()


@app.get("/api/dashboard")
@authenticated()
def dashboard():
    return {
        "courses": course_list(),
        "announcements": announcements(5),
        "assignments": assignments(),
        "academic_events": academic_events(),
        "unread_messages": unread_messages(),
        "preferences": preferences(),
    }


@app.get("/api/courses")
@authenticated()
def courses():
    return {"courses": course_list()}


@app.get("/api/courses/<int:course_id>")
@authenticated()
def course_detail(course_id):
    result = course(course_id)
    modules = rows(
        db(), "SELECT * FROM modules WHERE course_id=? ORDER BY position,id", course_id
    )
    lessons = rows(
        db(),
        """SELECT l.*, IIF(p.id IS NULL,0,1) AS completed FROM lessons l
        JOIN modules m ON m.id=l.module_id LEFT JOIN lesson_progress p ON p.lesson_id=l.id AND p.user_id=?
        WHERE m.course_id=? ORDER BY l.position,l.id""",
        g.user["id"],
        course_id,
    )
    for module in modules:
        module["lessons"] = [
            lesson for lesson in lessons if lesson["module_id"] == module["id"]
        ]
    tasks = rows(
        db(),
        "SELECT * FROM assignments WHERE course_id=? ORDER BY due_date,id",
        course_id,
    )
    student = g.user["role"] == "ESTUDIANTE"
    student_filter = " AND s.student_id=?" if student else ""
    params = (course_id, g.user["id"]) if student else (course_id,)
    columns = ",".join("s." + key.strip() for key in SUBMISSION.split(","))
    submissions = rows(
        db(),
        f"""SELECT {columns},CONVERT(varchar(18),s.record_version,1) AS record_version,
        u.full_name AS student_name FROM submissions s
        JOIN assignments a ON a.id=s.assignment_id JOIN users u ON u.id=s.student_id
        WHERE a.course_id=?{student_filter} ORDER BY s.submitted_at DESC""",
        *params,
    )
    for task in tasks:
        task["submissions"] = [
            item for item in submissions if item["assignment_id"] == task["id"]
        ]
    students = (
        []
        if student
        else rows(
            db(),
            """SELECT u.id,u.full_name,u.email FROM enrollments e
        JOIN users u ON u.id=e.student_id WHERE e.course_id=? ORDER BY u.full_name""",
            course_id,
        )
    )
    return {
        "course": result,
        "modules": modules,
        "assignments": tasks,
        "students": students,
    }


@app.post("/api/courses")
@authenticated(*ADMIN, recent=True)
def create_course():
    values = body()
    teacher = number(values, "teacherId")
    if not one(
        db(),
        "SELECT id FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=? AND role='DOCENTE' AND status='ACTIVE'",
        teacher,
    ):
        abort(400, "Selecciona un docente activo.")
    record = one(
        db(),
        """INSERT INTO courses (code,title,description,category,period,teacher_id)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?,?)""",
        field(values, "code", 50),
        field(values, "title", 200),
        field(values, "description", 5000),
        field(values, "category", 120),
        field(values, "period", 50),
        teacher,
    )
    audit("COURSE_CREATED", "COURSE", record["id"])
    return record, 201


@app.get("/api/admin/academic")
@authenticated(*ADMIN)
def academic_admin_overview():
    catalog = rows(
        db(),
        """SELECT c.*,u.full_name AS teacher_name,
        (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS enrollments,
        (SELECT COUNT(*) FROM modules m WHERE m.course_id=c.id) AS modules,
        (SELECT COUNT(*) FROM lessons l JOIN modules m ON m.id=l.module_id WHERE m.course_id=c.id) AS lessons,
        (SELECT COUNT(*) FROM assignments a WHERE a.course_id=c.id) AS assignments,
        (SELECT COUNT(*) FROM submissions s JOIN assignments a ON a.id=s.assignment_id WHERE a.course_id=c.id) AS submissions,
        (SELECT COUNT(*) FROM submissions s JOIN assignments a ON a.id=s.assignment_id WHERE a.course_id=c.id AND s.score IS NULL) AS pending_grades,
        (SELECT COUNT(*) FROM library_resources r WHERE r.course_id=c.id) AS resources,
        (SELECT COUNT(*) FROM quizzes q WHERE q.course_id=c.id) AS quizzes,
        (SELECT COUNT(*) FROM tutoring_slots t WHERE t.course_id=c.id) AS tutoring,
        (SELECT COUNT(*) FROM forum_threads f WHERE f.course_id=c.id) AS forums,
        (SELECT COUNT(*) FROM attendance_records a WHERE a.course_id=c.id) AS attendance
        FROM courses c JOIN users u ON u.id=c.teacher_id ORDER BY c.title""",
    )
    pending = one(
        db(),
        """SELECT
        (SELECT COUNT(*) FROM support_tickets WHERE status<>'RESUELTA') AS support,
        (SELECT COUNT(*) FROM forum_reports WHERE resolved_at IS NULL) AS forum_reports,
        (SELECT COUNT(*) FROM message_reports WHERE resolved_at IS NULL) AS message_reports""",
    )
    return {"courses": catalog, "pending": pending}


@app.patch("/api/admin/courses/<int:course_id>")
@authenticated(*ADMIN, recent=True)
def academic_admin_update_course(course_id):
    values = body()
    allowed = {"title", "description", "category", "period", "teacherId", "status"}
    if not values or not set(values) <= allowed:
        abort(400, "Selecciona los datos de la materia que deseas actualizar.")
    current = one(
        db(), "SELECT * FROM courses WITH (UPDLOCK,HOLDLOCK) WHERE id=?", course_id
    )
    if not current:
        abort(404, "Curso no disponible.")
    metadata = {
        key: field(values, key, limit) if key in values else current[key]
        for key, limit in (
            ("title", 200),
            ("description", 5000),
            ("category", 120),
            ("period", 50),
        )
    }
    teacher_id = number(values, "teacherId", current["teacher_id"])
    status = choice(values, "status", ("ACTIVE", "ARCHIVED"), current["status"])
    if (
        teacher_id != current["teacher_id"]
        or (status == "ACTIVE" and current["status"] == "ARCHIVED")
    ) and not one(
        db(),
        "SELECT id FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=? AND role='DOCENTE' AND status='ACTIVE'",
        teacher_id,
    ):
        abort(400, "Selecciona un docente activo.")
    staffing_changed = teacher_id != current["teacher_id"]
    archiving = status == "ARCHIVED" and current["status"] != "ARCHIVED"
    if (staffing_changed or archiving) and one(
        db(),
        """SELECT TOP 1 id FROM tutoring_slots WITH (UPDLOCK,HOLDLOCK)
        WHERE course_id=? AND cancelled_at IS NULL AND DATEADD(minute,duration_minutes,starts_at)>SYSUTCDATETIME()""",
        course_id,
    ):
        abort(
            409,
            "Cancela o finaliza las tutorías programadas antes de archivar o reasignar la materia.",
        )
    db().execute(
        """UPDATE courses SET title=?,description=?,category=?,period=?,teacher_id=?,status=? WHERE id=?""",
        metadata["title"],
        metadata["description"],
        metadata["category"],
        metadata["period"],
        teacher_id,
        status,
        course_id,
    )
    audit(
        "COURSE_UPDATED",
        "COURSE",
        course_id,
        previous_teacher=current["teacher_id"],
        teacher_id=teacher_id,
        previous_status=current["status"],
        status=status,
    )
    return {"ok": True}


@app.patch("/api/admin/tutoring/<int:slot_id>/cancel")
@authenticated(*ADMIN, recent=True)
def academic_admin_cancel_tutoring(slot_id):
    slot = tutoring_slot(slot_id)
    if slot["cancelled_at"] or not slot["upcoming"]:
        abort(409, "Selecciona una tutoría futura que todavía esté activa.")
    db().execute(
        "UPDATE tutoring_slots SET cancelled_at=SYSUTCDATETIME() WHERE id=?", slot_id
    )
    db().execute(
        """UPDATE tutoring_requests SET status='CANCELADA',updated_at=SYSUTCDATETIME()
        WHERE slot_id=? AND status IN ('ACEPTADA','PENDIENTE')""",
        slot_id,
    )
    audit("TUTORING_CANCELLED", "TUTORING", slot_id, administrator=True)
    return {"ok": True}


@app.post("/api/courses/<int:course_id>/enroll")
@authenticated(*ADMIN, recent=True)
def enroll(course_id):
    course(course_id)
    student = number(body(), "studentId")
    if not one(
        db(),
        "SELECT id FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=? AND role='ESTUDIANTE' AND status='ACTIVE'",
        student,
    ):
        abort(400, "Selecciona un estudiante activo.")
    db().execute(
        "INSERT INTO enrollments (course_id,student_id) VALUES (?,?)",
        course_id,
        student,
    )
    audit("STUDENT_ENROLLED", "COURSE", course_id, student_id=student)
    return {"ok": True}, 201


@app.delete("/api/courses/<int:course_id>/enroll/<int:student_id>")
@authenticated(*ADMIN, recent=True)
def unenroll(course_id, student_id):
    course(course_id)
    db().execute(
        "DELETE FROM enrollments WHERE course_id=? AND student_id=?",
        course_id,
        student_id,
    )
    audit("STUDENT_UNENROLLED", "COURSE", course_id, student_id=student_id)
    return {"ok": True}


@app.post("/api/courses/<int:course_id>/modules")
@authenticated("DOCENTE")
def create_module(course_id):
    course(course_id, edit=True)
    values = body()
    record = one(
        db(),
        """INSERT INTO modules (course_id,title,summary,position)
        OUTPUT INSERTED.id VALUES (?,?,?,?)""",
        course_id,
        field(values, "title", 200),
        field(values, "summary", 5000, False),
        number(values, "position", 1),
    )
    audit("MODULE_CREATED", "MODULE", record["id"])
    return record, 201


def parent_id(table, key, record_id):
    record = one(db(), f"SELECT [{key}] FROM [{table}] WHERE id=?", record_id)
    if not record:
        abort(404, "Recurso no disponible.")
    return record[key]


@app.post("/api/modules/<int:module_id>/lessons")
@authenticated("DOCENTE")
def create_lesson(module_id):
    course(parent_id("modules", "course_id", module_id), edit=True)
    values = body()
    content_type = choice(values, "contentType", ("LECTURA", "VIDEO", "RECURSO"))
    content = field(values, "contentBody", 20000)
    if content_type != "LECTURA" and not web_url(content):
        abort(400, "Ingresa un enlace HTTP o HTTPS válido al recurso.")
    record = one(
        db(),
        """INSERT INTO lessons (module_id,title,content_type,content_body,duration_minutes,position)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?,?)""",
        module_id,
        field(values, "title", 200),
        content_type,
        content,
        number(values, "durationMinutes", 15),
        number(values, "position", 1),
    )
    audit("LESSON_CREATED", "LESSON", record["id"])
    return record, 201


@app.route("/api/lessons/<int:lesson_id>/complete", methods=["POST", "DELETE"])
@authenticated("ESTUDIANTE")
def progress(lesson_id):
    module_id = parent_id("lessons", "module_id", lesson_id)
    course(parent_id("modules", "course_id", module_id))
    if request.method == "DELETE":
        db().execute(
            "DELETE FROM lesson_progress WHERE user_id=? AND lesson_id=?",
            g.user["id"],
            lesson_id,
        )
    elif not one(
        db(),
        """SELECT id FROM lesson_progress WITH (UPDLOCK,HOLDLOCK)
            WHERE user_id=? AND lesson_id=?""",
        g.user["id"],
        lesson_id,
    ):
        db().execute(
            "INSERT INTO lesson_progress (user_id,lesson_id) VALUES (?,?)",
            g.user["id"],
            lesson_id,
        )
    return {"ok": True}


@app.post("/api/courses/<int:course_id>/assignments")
@authenticated("DOCENTE")
def create_assignment(course_id):
    course(course_id, edit=True)
    values = body()
    try:
        due = date.fromisoformat(field(values, "dueDate", 10))
    except ValueError:
        abort(400, "La fecha de entrega no es válida.")
    record = one(
        db(),
        """INSERT INTO assignments (course_id,title,instructions,due_date,max_score,created_by)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?,?)""",
        course_id,
        field(values, "title", 200),
        field(values, "instructions", 10000),
        due,
        number(values, "maxScore", 100, maximum=10000, integer=False),
        g.user["id"],
    )
    audit("ASSIGNMENT_CREATED", "ASSIGNMENT", record["id"])
    return record, 201


def inspect_upload(payload, assignment_id):
    processing_lock("SAVIA_PDF_SCANNER")
    try:
        verified = verify_pdf(payload)
    except PDFRejected as error:
        audit("FILE_REJECTED", "ASSIGNMENT", assignment_id, reason="policy")
        db().commit()
        abort(422, str(error))
    except ScanUnavailable as error:
        audit("FILE_SCAN_FAILED", "ASSIGNMENT", assignment_id)
        db().commit()
        abort(503, str(error))
    return verified


def version_matches(supplied, existing):
    if supplied is not None and (
        not isinstance(supplied, str) or supplied.upper() != existing.upper()
    ):
        abort(
            409,
            "Los datos cambiaron mientras trabajabas. Actualiza la página antes de continuar.",
        )


@app.post("/api/assignments/<int:assignment_id>/submit")
@authenticated("ESTUDIANTE")
def submit(assignment_id):
    course_id = parent_id("assignments", "course_id", assignment_id)
    course(course_id)
    reserve_operations(
        (f"submission-user:{g.user['id']}", 10),
        (f"submission-ip:{request.remote_addr}", 30),
    )
    processing_lock(f"SAVIA_SUBMISSION_{g.user['id']}")
    if request.mimetype not in (
        "multipart/form-data",
        "application/x-www-form-urlencoded",
    ):
        abort(415, "Envía la entrega como formulario.")
    if request.mimetype == "application/x-www-form-urlencoded":
        request.max_content_length = JSON_LIMIT
    if (
        any(len(request.form.getlist(key)) != 1 for key in request.form)
        or len(request.files.getlist("file")) > 1
    ):
        abort(400, "No se permiten campos ni archivos duplicados.")
    if any(key not in ("file",) for key in request.files):
        abort(400, "Envía solamente un archivo PDF.")
    preview = one(
        db(),
        """SELECT score,CONVERT(varchar(18),record_version,1) AS record_version
        FROM submissions WHERE assignment_id=? AND student_id=?""",
        assignment_id,
        g.user["id"],
    )
    if preview:
        if preview["score"] is not None:
            abort(409, "La entrega ya está calificada.")
        version_matches(request.form.get("version"), preview["record_version"])
    content = field(request.form, "content", 12000, False)
    link = field(request.form, "attachmentUrl", 500, False)
    if link and not web_url(link):
        abort(400, "El enlace debe comenzar con https:// o http://.")
    upload = request.files.get("file")
    name = None
    payload = None
    verified = None
    storage_key = None
    if upload and upload.filename:
        if upload.mimetype not in ("", "application/pdf", "application/octet-stream"):
            abort(415, "El archivo debe tener formato PDF.")
        try:
            name = pdf_filename(upload.filename)
        except PDFRejected as error:
            abort(422, str(error))
        payload = upload.stream.read(MAX_PDF_BYTES + 1)
        if not payload or len(payload) > MAX_PDF_BYTES:
            abort(413, "El PDF debe tener un tamaño máximo de 5 MB.")
        check_quota(assignment_id, len(payload))
        verified = inspect_upload(payload, assignment_id)
        storage_key = secrets.token_hex(24)
    if not (content or link or payload):
        abort(400, "Agrega texto, un enlace o un PDF.")
    validate_write_session()
    if not one(
        db(),
        """SELECT id FROM enrollments WITH (UPDLOCK,HOLDLOCK)
        WHERE course_id=? AND student_id=?""",
        course_id,
        g.user["id"],
    ):
        abort(404, "Curso no disponible.")
    existing = one(
        db(),
        """SELECT id,score,CONVERT(varchar(18),record_version,1) AS record_version
        FROM submissions WITH (UPDLOCK,HOLDLOCK)
        WHERE assignment_id=? AND student_id=?""",
        assignment_id,
        g.user["id"],
    )
    if payload:
        check_quota(assignment_id, len(payload))
    args = (
        content,
        link or None,
        name,
        len(payload) if payload else None,
        pyodbc.Binary(payload) if payload else None,
        storage_key,
        verified.digest if verified else None,
        "CLEAN" if verified else None,
        verified.engine if verified else None,
        int(bool(verified)),
    )
    if existing:
        if existing["score"] is not None:
            abort(409, "La entrega ya está calificada.")
        version_matches(request.form.get("version"), existing["record_version"])
        db().execute(
            """UPDATE submissions SET content=?,attachment_url=?,file_name=?,file_size=?,file_data=?,
            file_storage_key=?,file_sha256=?,file_scan_status=?,file_scan_engine=?,
            file_scanned_at=CASE WHEN ?=1 THEN SYSUTCDATETIME() ELSE NULL END,submitted_at=SYSUTCDATETIME()
            WHERE id=?""",
            *args,
            existing["id"],
        )
        record = {"id": existing["id"]}
    else:
        if request.form.get("version") is not None:
            abort(409, "La entrega cambió. Actualiza la página.")
        record = one(
            db(),
            """INSERT INTO submissions (content,attachment_url,file_name,file_size,file_data,
            file_storage_key,file_sha256,file_scan_status,file_scan_engine,file_scanned_at,assignment_id,student_id)
            OUTPUT INSERTED.id VALUES (?,?,?,?,?,?,?,?,?,CASE WHEN ?=1 THEN SYSUTCDATETIME() ELSE NULL END,?,?)""",
            *args,
            assignment_id,
            g.user["id"],
        )
    audit(
        "ASSIGNMENT_SUBMITTED", "SUBMISSION", record["id"], pdf_verified=bool(verified)
    )
    return record, 201


def check_quota(assignment_id, file_size):
    quota = one(
        db(),
        """SELECT COALESCE(SUM(CAST(file_size AS bigint)),0) AS total,COUNT(*) AS files
        FROM submissions WHERE student_id=? AND assignment_id<>? AND file_data IS NOT NULL""",
        g.user["id"],
        assignment_id,
    )
    if (
        quota["total"] + file_size > BASE_QUOTA_BYTES
        or quota["files"] >= MAX_STUDENT_FILES
    ):
        abort(
            409,
            "Has alcanzado tu cuota de 50 MB o 100 archivos. Contacta a Administración.",
        )


@app.get("/api/submissions/<int:submission_id>/file")
@authenticated()
def download(submission_id):
    record = one(
        db(),
        """SELECT s.student_id,s.file_name,a.course_id FROM submissions s
        JOIN assignments a ON a.id=s.assignment_id WHERE s.id=?""",
        submission_id,
    )
    if not record:
        abort(404, "Archivo no disponible.")
    course(record["course_id"])
    if g.user["role"] == "ESTUDIANTE" and g.user["id"] != record["student_id"]:
        abort(404, "Archivo no disponible.")
    reserve_operations(
        (f"download-user:{g.user['id']}", 60),
        (f"download-ip:{request.remote_addr}", 150),
    )
    attachment = one(
        db(),
        """SELECT file_data,file_name,file_scan_status,file_sha256,file_scan_engine,
        record_version FROM submissions WHERE id=?""",
        submission_id,
    )
    if not attachment or not attachment["file_data"]:
        abort(404, "Archivo no disponible.")
    payload = bytes(attachment["file_data"])
    row_version = pyodbc.Binary(bytes(attachment["record_version"]))
    if attachment["file_scan_status"] == "BLOCKED":
        abort(422, "El PDF está bloqueado por la revisión de seguridad.")
    if attachment["file_scan_status"] is None:
        processing_lock("SAVIA_PDF_SCANNER")
        try:
            verified = verify_pdf(payload)
        except PDFRejected:
            changed = (
                db()
                .execute(
                    """UPDATE submissions SET file_scan_status='BLOCKED',file_scanned_at=SYSUTCDATETIME()
                WHERE id=? AND record_version=?""",
                    submission_id,
                    row_version,
                )
                .rowcount
            )
            if changed:
                audit("FILE_BLOCKED", "SUBMISSION", submission_id)
            db().commit()
            abort(422, "El PDF está bloqueado por la revisión de seguridad.")
        except ScanUnavailable as error:
            abort(503, str(error))
        changed = (
            db()
            .execute(
                """UPDATE submissions SET file_scan_status='CLEAN',file_scan_engine=?,file_sha256=?,
            file_storage_key=?,file_scanned_at=SYSUTCDATETIME()
            WHERE id=? AND record_version=?""",
                verified.engine,
                verified.digest,
                secrets.token_hex(24),
                submission_id,
                row_version,
            )
            .rowcount
        )
        if not changed:
            abort(409, "El archivo cambió. Vuelve a descargarlo.")
        audit("FILE_VERIFIED", "SUBMISSION", submission_id)
    elif attachment["file_sha256"] != hashlib.sha256(payload).hexdigest():
        changed = (
            db()
            .execute(
                """UPDATE submissions SET file_scan_status='BLOCKED'
            WHERE id=? AND record_version=?""",
                submission_id,
                row_version,
            )
            .rowcount
        )
        if changed:
            audit("FILE_INTEGRITY_FAILED", "SUBMISSION", submission_id)
        db().commit()
        abort(422, "El PDF está bloqueado por un problema de integridad.")
    course(record["course_id"])
    try:
        name = pdf_filename(attachment["file_name"] or "entrega.pdf")
    except PDFRejected:
        name = "entrega.pdf"
    response = send_file(
        io.BytesIO(payload),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=name,
        conditional=False,
        etag=False,
        max_age=0,
    )
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'; sandbox"
    )
    audit("FILE_DOWNLOADED", "SUBMISSION", submission_id)
    return response


@app.patch("/api/submissions/<int:submission_id>/grade")
@authenticated("DOCENTE", recent=True)
def grade(submission_id):
    record = one(
        db(),
        """SELECT a.course_id,a.max_score,CONVERT(varchar(18),s.record_version,1) AS record_version
        FROM submissions s WITH (UPDLOCK,HOLDLOCK)
        JOIN assignments a ON a.id=s.assignment_id WHERE s.id=?""",
        submission_id,
    )
    if not record:
        abort(404, "Entrega no disponible.")
    course(record["course_id"], edit=True)
    values = body()
    version_matches(values.get("version"), record["record_version"])
    score = number(
        values, "score", minimum=0, maximum=record["max_score"], integer=False
    )
    db().execute(
        """UPDATE submissions SET score=?,feedback=?,graded_by=?,graded_at=SYSUTCDATETIME()
        WHERE id=?""",
        score,
        field(values, "feedback", 12000, False),
        g.user["id"],
        submission_id,
    )
    audit("SUBMISSION_GRADED", "SUBMISSION", submission_id)
    return {"ok": True}


@app.get("/api/grades")
@authenticated()
def grades():
    condition, params = scope()
    student_filter = ""
    if g.user["role"] == "ESTUDIANTE":
        student_filter = " AND s.student_id=?"
        params = (g.user["id"], *params)
    return {
        "items": rows(
            db(),
            f"""SELECT s.id AS submission_id,s.student_id,s.score,s.feedback,
        u.full_name AS student_name,a.title,a.max_score,c.title AS course_title FROM assignments a
        JOIN courses c ON c.id=a.course_id LEFT JOIN submissions s ON s.assignment_id=a.id{student_filter}
        LEFT JOIN users u ON u.id=s.student_id WHERE ({condition}) ORDER BY c.title,a.due_date""",
            *params,
        )
    }


@app.get("/api/calendar")
@authenticated()
def calendar():
    return {
        "events": sorted(
            assignments() + academic_events(), key=lambda event: event["due_date"]
        )
    }


@app.get("/api/announcements")
@authenticated()
def notices():
    return {"announcements": announcements(100)}


@app.post("/api/announcements")
@authenticated("DOCENTE", *ADMIN)
def publish_notice():
    values = body()
    course_id = values.get("courseId")
    if course_id is not None:
        course(number(values, "courseId"), edit=g.user["role"] == "DOCENTE")
    elif g.user["role"] == "DOCENTE":
        abort(403, "Selecciona uno de tus cursos.")
    else:
        require_recent_auth()
    record = one(
        db(),
        """INSERT INTO announcements (course_id,author_id,title,body,priority)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?)""",
        course_id,
        g.user["id"],
        field(values, "title", 200),
        field(values, "body", 12000),
        choice(values, "priority", ("NORMAL", "IMPORTANTE"), "NORMAL"),
    )
    audit("ANNOUNCEMENT_PUBLISHED", "ANNOUNCEMENT", record["id"])
    return record, 201


@app.get("/api/admin/users")
@authenticated(*ADMIN)
def users():
    return {"users": rows(db(), f"SELECT {PUBLIC_USER} FROM users ORDER BY full_name")}


@app.post("/api/admin/users")
@authenticated(*ADMIN, recent=True)
def create_user():
    values = body()
    role = choice(values, "role", ROLES)
    if role == "SUPERADMIN" and g.user["role"] != "SUPERADMIN":
        abort(403, "Ese rol requiere un superadministrador.")
    record = one(
        db(),
        """INSERT INTO users (full_name,email,password_hash,role,department)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?)""",
        field(values, "fullName", 120),
        valid_email(values),
        hash_password(new_password(values)),
        role,
        field(values, "department", 120, False),
    )
    audit("USER_CREATED", "USER", record["id"], role=role)
    if role in ADMIN:
        audit("PRIVILEGE_CHANGED", "USER", record["id"], role=role)
    return record, 201


@app.patch("/api/admin/users/<int:user_id>")
@authenticated(*ADMIN, recent=True)
def update_user(user_id):
    if user_id == g.user["id"]:
        abort(400, "Otra persona autorizada debe modificar tu rol o estado.")
    user = one(
        db(),
        f"SELECT {PUBLIC_USER} FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        user_id,
    )
    if not user:
        abort(404, "Usuario no encontrado.")
    values = body()
    role = choice(values, "role", ROLES, user["role"])
    status = choice(values, "status", ("ACTIVE", "SUSPENDED"), user["status"])
    if "SUPERADMIN" in (role, user["role"]) and g.user["role"] != "SUPERADMIN":
        abort(403, "Ese cambio requiere un superadministrador.")
    if (
        user["role"] == "SUPERADMIN"
        and user["status"] == "ACTIVE"
        and (role != "SUPERADMIN" or status != "ACTIVE")
    ):
        if not one(
            db(),
            "SELECT TOP 1 id FROM users WITH (UPDLOCK,HOLDLOCK) WHERE role='SUPERADMIN' AND status='ACTIVE' AND id<>?",
            user_id,
        ):
            abort(409, "Debe conservarse al menos un superadministrador activo.")
    full_name = (
        field(values, "fullName", 120) if "fullName" in values else user["full_name"]
    )
    department = (
        field(values, "department", 120, False)
        if "department" in values
        else user["department"]
    )
    db().execute(
        "UPDATE users SET full_name=?,department=?,role=?,status=?,updated_at=SYSUTCDATETIME() WHERE id=?",
        full_name,
        department,
        role,
        status,
        user_id,
    )
    if status == "SUSPENDED" or role != user["role"]:
        db().execute(
            "UPDATE sessions SET revoked_at=SYSUTCDATETIME() WHERE user_id=? AND revoked_at IS NULL",
            user_id,
        )
        db().execute(
            "UPDATE auth_challenges SET used_at=SYSUTCDATETIME() WHERE user_id=? AND used_at IS NULL",
            user_id,
        )
        db().execute(
            "UPDATE email_tokens SET used_at=SYSUTCDATETIME() WHERE user_id=? AND used_at IS NULL",
            user_id,
        )
    if role != user["role"] or status != user["status"]:
        account_notice(
            user,
            "El rol o estado de tu cuenta fue actualizado por Administración Académica.",
        )
    audit("USER_UPDATED", "USER", user_id, role=role, status=status)
    if role != user["role"] and (role in ADMIN or user["role"] in ADMIN):
        audit(
            "PRIVILEGE_CHANGED", "USER", user_id, role=role, previous_role=user["role"]
        )
    return {"ok": True}


# Servicios académicos de la fase 7. Todos los identificadores se comprueban contra el alcance del usuario.


def ticket_access(ticket_id, lock=False):
    hint = " WITH (UPDLOCK,HOLDLOCK)" if lock else ""
    ticket = one(db(), f"SELECT * FROM support_tickets{hint} WHERE id=?", ticket_id)
    if not ticket or (
        g.user["role"] not in ADMIN and ticket["requester_id"] != g.user["id"]
    ):
        abort(404, "Solicitud no disponible.")
    return ticket


@app.get("/api/support")
@authenticated()
def support_list():
    condition = "1=1" if g.user["role"] in ADMIN else "t.requester_id=?"
    params = () if g.user["role"] in ADMIN else (g.user["id"],)
    return {
        "tickets": rows(
            db(),
            f"""SELECT TOP (200) t.*,u.full_name AS requester_name,a.full_name AS assigned_name
        FROM support_tickets t JOIN users u ON u.id=t.requester_id LEFT JOIN users a ON a.id=t.assigned_to
        WHERE {condition} ORDER BY t.updated_at DESC,t.id DESC""",
            *params,
        )
    }


@app.post("/api/support")
@authenticated()
def support_create():
    values = body()
    record = one(
        db(),
        """INSERT INTO support_tickets(requester_id,category,title) OUTPUT INSERTED.id VALUES (?,?,?)""",
        g.user["id"],
        choice(values, "category", ("ACCESO", "CURSOS", "TECNICO", "OTRO")),
        field(values, "title", 200),
    )
    db().execute(
        "INSERT INTO support_messages(ticket_id,author_id,body) VALUES (?,?,?)",
        record["id"],
        g.user["id"],
        field(values, "body", 4000),
    )
    audit("SUPPORT_CREATED", "TICKET", record["id"])
    return record, 201


@app.get("/api/support/<int:ticket_id>")
@authenticated()
def support_detail(ticket_id):
    ticket = ticket_access(ticket_id)
    messages = rows(
        db(),
        """SELECT m.id,m.body,m.created_at,u.full_name AS author_name FROM support_messages m
        JOIN users u ON u.id=m.author_id WHERE m.ticket_id=? ORDER BY m.id""",
        ticket_id,
    )
    return {"ticket": ticket, "messages": messages}


@app.post("/api/support/<int:ticket_id>/reply")
@authenticated()
def support_reply(ticket_id):
    ticket = ticket_access(ticket_id, lock=True)
    if ticket["status"] == "RESUELTA":
        abort(409, "La solicitud está resuelta.")
    if (
        one(
            db(),
            "SELECT COUNT(*) AS total FROM support_messages WHERE ticket_id=?",
            ticket_id,
        )["total"]
        >= 200
    ):
        abort(409, "La solicitud alcanzó el límite de mensajes.")
    db().execute(
        "INSERT INTO support_messages(ticket_id,author_id,body) VALUES (?,?,?)",
        ticket_id,
        g.user["id"],
        field(body(), "body", 4000),
    )
    db().execute(
        "UPDATE support_tickets SET updated_at=SYSUTCDATETIME() WHERE id=?", ticket_id
    )
    return {"ok": True}, 201


@app.patch("/api/support/<int:ticket_id>")
@authenticated(*ADMIN)
def support_status(ticket_id):
    ticket_access(ticket_id, lock=True)
    status = choice(body(), "status", ("ABIERTA", "EN_CURSO", "RESUELTA"))
    db().execute(
        "UPDATE support_tickets SET status=?,assigned_to=?,updated_at=SYSUTCDATETIME() WHERE id=?",
        status,
        g.user["id"],
        ticket_id,
    )
    audit("SUPPORT_STATUS", "TICKET", ticket_id, status=status)
    return {"ok": True}


@app.get("/api/library")
@authenticated()
def library():
    condition, params = scope()
    resources = rows(
        db(),
        f"""SELECT TOP (300) r.*,c.title AS course_title,c.status AS course_status FROM library_resources r
        JOIN courses c ON c.id=r.course_id WHERE {condition} ORDER BY r.updated_at DESC,r.id DESC""",
        *params,
    )
    lessons = rows(
        db(),
        f"""SELECT TOP (300) l.id,l.title,l.content_type AS resource_type,l.content_body AS body,
        m.title AS topic,c.id AS course_id,c.title AS course_title FROM lessons l JOIN modules m ON l.module_id=m.id
        JOIN courses c ON c.id=m.course_id WHERE {condition} ORDER BY c.title,m.position,l.position,l.id""",
        *params,
    )
    return {"resources": resources, "lessons": lessons, "courses": course_list()}


def library_values(values):
    resource_type = choice(values, "resourceType", ("LECTURA", "VIDEO", "RECURSO"))
    content = field(values, "body", 12000)
    if resource_type != "LECTURA" and not web_url(content):
        abort(400, "Ingresa un enlace web válido.")
    return (
        field(values, "title", 200),
        field(values, "topic", 120),
        resource_type,
        content,
    )


def save_library_version(resource_id):
    db().execute(
        """INSERT INTO library_versions(resource_id,revision,title,topic,resource_type,body,author_id)
        SELECT id,revision,title,topic,resource_type,body,author_id FROM library_resources WHERE id=?""",
        resource_id,
    )


@app.post("/api/library")
@authenticated("DOCENTE")
def library_create():
    values = body()
    course_id = number(values, "courseId")
    course(course_id, edit=True)
    record = one(
        db(),
        """INSERT INTO library_resources(course_id,author_id,title,topic,resource_type,body)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?,?)""",
        course_id,
        g.user["id"],
        *library_values(values),
    )
    save_library_version(record["id"])
    audit("LIBRARY_CREATED", "RESOURCE", record["id"])
    return record, 201


@app.patch("/api/library/<int:resource_id>")
@authenticated("DOCENTE")
def library_update(resource_id):
    resource = one(
        db(),
        "SELECT * FROM library_resources WITH (UPDLOCK,HOLDLOCK) WHERE id=?",
        resource_id,
    )
    if not resource:
        abort(404, "Recurso no disponible.")
    course(resource["course_id"], edit=True)
    values = body()
    if number(values, "revision") != resource["revision"]:
        abort(409, "El recurso cambió. Vuelve a cargarlo.")
    db().execute(
        """UPDATE library_resources SET title=?,topic=?,resource_type=?,body=?,author_id=?,
        revision=revision+1,updated_at=SYSUTCDATETIME() WHERE id=?""",
        *library_values(values),
        g.user["id"],
        resource_id,
    )
    save_library_version(resource_id)
    audit("LIBRARY_UPDATED", "RESOURCE", resource_id)
    return {"ok": True}


@app.get("/api/library/<int:resource_id>/versions")
@authenticated()
def library_versions(resource_id):
    resource = one(
        db(), "SELECT course_id FROM library_resources WHERE id=?", resource_id
    )
    if not resource:
        abort(404, "Recurso no disponible.")
    course(resource["course_id"])
    return {
        "versions": rows(
            db(),
            """SELECT v.*,u.full_name AS author_name FROM library_versions v
        JOIN users u ON u.id=v.author_id WHERE resource_id=? ORDER BY revision DESC""",
            resource_id,
        )
    }


@app.get("/api/tutoring")
@authenticated()
def tutoring_list():
    condition, params = scope()
    slots = rows(
        db(),
        f"""SELECT TOP (200) s.*,c.title AS course_title,c.status AS course_status,u.full_name AS teacher_name,
        (SELECT COUNT(*) FROM tutoring_requests r WHERE r.slot_id=s.id AND r.status='ACEPTADA') AS accepted
        FROM tutoring_slots s JOIN courses c ON c.id=s.course_id JOIN users u ON u.id=s.teacher_id
        WHERE {condition} ORDER BY s.starts_at DESC,s.id DESC""",
        *params,
    )
    requests = rows(
        db(),
        f"""SELECT r.*,u.full_name AS student_name FROM tutoring_requests r
        JOIN tutoring_slots s ON r.slot_id=s.id JOIN courses c ON c.id=s.course_id JOIN users u ON u.id=r.student_id
        WHERE ({condition}) {"AND r.student_id=?" if g.user["role"] == "ESTUDIANTE" else ""}
        ORDER BY r.created_at DESC""",
        *params,
        *((g.user["id"],) if g.user["role"] == "ESTUDIANTE" else ()),
    )
    for slot in slots:
        slot["requests"] = [r for r in requests if r["slot_id"] == slot["id"]]
    return {"slots": slots, "courses": course_list()}


@app.post("/api/tutoring")
@authenticated("DOCENTE")
def tutoring_create():
    values = body()
    course_id = number(values, "courseId")
    course(course_id, edit=True)
    try:
        start = datetime.fromisoformat(field(values, "startsAt", 32))
        if start.tzinfo is not None:
            raise ValueError()
    except ValueError:
        abort(400, "Indica una fecha y hora válida en UTC.")
    duration = number(values, "duration", minimum=15, maximum=120)
    teacher_id = g.user["id"]
    # Serializar por docente para evitar horarios superpuestos aun con solicitudes simultáneas.
    db().execute("SELECT id FROM users WITH (UPDLOCK,HOLDLOCK) WHERE id=?", teacher_id)
    if (
        one(
            db(),
            "SELECT IIF(? > SYSUTCDATETIME() AND ? < DATEADD(day,365,SYSUTCDATETIME()),1,0) AS valid",
            start,
            start,
        )["valid"]
        != 1
    ):
        abort(400, "Selecciona una fecha futura dentro del próximo año.")
    if one(
        db(),
        """SELECT TOP 1 id FROM tutoring_slots WHERE teacher_id=? AND
        (starts_at=? OR (cancelled_at IS NULL AND starts_at<DATEADD(minute,?,?) AND DATEADD(minute,duration_minutes,starts_at)>?))""",
        teacher_id,
        start,
        duration,
        start,
        start,
    ):
        abort(409, "Ya tienes una tutoría en ese horario.")
    record = one(
        db(),
        """INSERT INTO tutoring_slots(course_id,teacher_id,topic,starts_at,duration_minutes,capacity)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?,?)""",
        course_id,
        teacher_id,
        field(values, "topic", 200),
        start,
        duration,
        number(values, "capacity", minimum=1, maximum=30),
    )
    audit("TUTORING_CREATED", "TUTORING", record["id"])
    return record, 201


def tutoring_slot(slot_id):
    slot = one(
        db(),
        """SELECT *,IIF(starts_at>SYSUTCDATETIME(),1,0) AS upcoming,
        IIF(DATEADD(minute,duration_minutes,starts_at)<=SYSUTCDATETIME(),1,0) AS finished
        FROM tutoring_slots WITH (UPDLOCK,HOLDLOCK) WHERE id=?""",
        slot_id,
    )
    if not slot:
        abort(404, "Tutoría no disponible.")
    course(slot["course_id"])
    return slot


@app.post("/api/tutoring/<int:slot_id>/request")
@authenticated("ESTUDIANTE")
def tutoring_request(slot_id):
    slot = tutoring_slot(slot_id)
    if slot["cancelled_at"] or not slot["upcoming"]:
        abort(409, "La tutoría ya no está disponible.")
    if one(
        db(),
        "SELECT id FROM tutoring_requests WHERE slot_id=? AND student_id=?",
        slot_id,
        g.user["id"],
    ):
        abort(409, "Ya existe una solicitud para esta tutoría.")
    record = one(
        db(),
        """INSERT INTO tutoring_requests(slot_id,student_id,reason)
        OUTPUT INSERTED.id VALUES (?,?,?)""",
        slot_id,
        g.user["id"],
        field(body(), "reason", 1000),
    )
    audit("TUTORING_REQUESTED", "TUTORING", slot_id)
    return record, 201


@app.patch("/api/tutoring/<int:slot_id>/requests/<int:request_id>")
@authenticated("DOCENTE", "ESTUDIANTE")
def tutoring_decision(slot_id, request_id):
    slot = tutoring_slot(slot_id)
    item = one(
        db(),
        "SELECT * FROM tutoring_requests WHERE id=? AND slot_id=?",
        request_id,
        slot_id,
    )
    if not item or (
        g.user["role"] == "ESTUDIANTE" and item["student_id"] != g.user["id"]
    ):
        abort(404, "Solicitud no disponible.")
    if slot["cancelled_at"]:
        abort(409, "Tutoría cancelada.")
    status = choice(
        body(), "status", ("ACEPTADA", "RECHAZADA", "CANCELADA", "ASISTIO", "AUSENTE")
    )
    if g.user["role"] == "ESTUDIANTE":
        if (
            status != "CANCELADA"
            or item["status"] not in ("PENDIENTE", "ACEPTADA")
            or not slot["upcoming"]
        ):
            abort(403, "Solo puedes cancelar tu solicitud antes de la tutoría.")
    else:
        if slot["teacher_id"] != g.user["id"]:
            abort(403, "Solo el docente responsable puede responder.")
        if status in ("ACEPTADA", "RECHAZADA") and (
            item["status"] != "PENDIENTE" or not slot["upcoming"]
        ):
            abort(409, "La solicitud ya fue atendida o venció.")
        if status in ("ASISTIO", "AUSENTE") and (
            item["status"] != "ACEPTADA" or not slot["finished"]
        ):
            abort(409, "Registra asistencia al finalizar la tutoría.")
        if status == "CANCELADA":
            abort(403, "Usa la cancelación de tutoría.")
        if (
            status == "ACEPTADA"
            and one(
                db(),
                "SELECT COUNT(*) AS total FROM tutoring_requests WHERE slot_id=? AND status='ACEPTADA'",
                slot_id,
            )["total"]
            >= slot["capacity"]
        ):
            abort(409, "No hay cupos disponibles.")
    db().execute(
        "UPDATE tutoring_requests SET status=?,updated_at=SYSUTCDATETIME() WHERE id=?",
        status,
        request_id,
    )
    audit("TUTORING_STATUS", "TUTORING_REQUEST", request_id, status=status)
    return {"ok": True}


@app.patch("/api/tutoring/<int:slot_id>")
@authenticated("DOCENTE")
def tutoring_cancel(slot_id):
    slot = tutoring_slot(slot_id)
    if (
        slot["teacher_id"] != g.user["id"]
        or slot["cancelled_at"]
        or not slot["upcoming"]
    ):
        abort(409, "La tutoría no se puede cancelar.")
    if choice(body(), "status", ("CANCELADA",)) != "CANCELADA":
        abort(400)
    db().execute(
        "UPDATE tutoring_slots SET cancelled_at=SYSUTCDATETIME() WHERE id=?", slot_id
    )
    db().execute(
        "UPDATE tutoring_requests SET status='CANCELADA',updated_at=SYSUTCDATETIME() WHERE slot_id=? AND status IN ('ACEPTADA','PENDIENTE')",
        slot_id,
    )
    audit("TUTORING_CANCELLED", "TUTORING", slot_id)
    return {"ok": True}


def thread_access(thread_id, lock=False):
    hint = " WITH (UPDLOCK,HOLDLOCK)" if lock else ""
    thread = one(db(), f"SELECT * FROM forum_threads{hint} WHERE id=?", thread_id)
    if not thread:
        abort(404, "Conversación no disponible.")
    thread["course_status"] = course(thread["course_id"])["status"]
    return thread


@app.get("/api/forums")
@authenticated()
def forums_list():
    condition, params = scope()
    return {
        "threads": rows(
            db(),
            f"""SELECT TOP (200) t.*,c.title AS course_title,u.full_name AS author_name,
        (SELECT COUNT(*) FROM forum_posts p WHERE p.thread_id=t.id AND p.hidden=0) AS posts
        FROM forum_threads t JOIN courses c ON c.id=t.course_id JOIN users u ON u.id=t.author_id
        WHERE {condition} ORDER BY t.id DESC""",
            *params,
        ),
        "courses": course_list(),
    }


@app.post("/api/forums")
@authenticated("DOCENTE", "ESTUDIANTE")
def forum_create():
    values = body()
    course_id = number(values, "courseId")
    course(course_id)
    record = one(
        db(),
        "INSERT INTO forum_threads(course_id,author_id,title) OUTPUT INSERTED.id VALUES (?,?,?)",
        course_id,
        g.user["id"],
        field(values, "title", 200),
    )
    db().execute(
        "INSERT INTO forum_posts(thread_id,author_id,body) VALUES (?,?,?)",
        record["id"],
        g.user["id"],
        field(values, "body", 4000),
    )
    audit("FORUM_THREAD_CREATED", "THREAD", record["id"])
    return record, 201


@app.get("/api/forums/<int:thread_id>")
@authenticated()
def forum_detail(thread_id):
    thread = thread_access(thread_id)
    moderator = g.user["role"] != "ESTUDIANTE"
    posts = rows(
        db(),
        f"""SELECT p.*,u.full_name AS author_name FROM forum_posts p JOIN users u ON u.id=p.author_id
        WHERE p.thread_id=? {"AND p.hidden=0" if not moderator else ""} ORDER BY p.id""",
        thread_id,
    )
    reports = (
        rows(
            db(),
            """SELECT r.id,r.post_id,r.reason,r.created_at,r.resolved_at FROM forum_reports r
        JOIN forum_posts p ON p.id=r.post_id WHERE p.thread_id=? AND r.resolved_at IS NULL ORDER BY r.id""",
            thread_id,
        )
        if moderator
        else []
    )
    return {"thread": thread, "posts": posts, "reports": reports}


@app.post("/api/forums/<int:thread_id>/reply")
@authenticated("DOCENTE", "ESTUDIANTE")
def forum_reply(thread_id):
    thread = thread_access(thread_id, lock=True)
    if (
        thread["closed"]
        or one(
            db(),
            "SELECT COUNT(*) AS total FROM forum_posts WHERE thread_id=?",
            thread_id,
        )["total"]
        >= 300
    ):
        abort(409, "La conversación está cerrada o alcanzó el límite de mensajes.")
    record = one(
        db(),
        "INSERT INTO forum_posts(thread_id,author_id,body) OUTPUT INSERTED.id VALUES (?,?,?)",
        thread_id,
        g.user["id"],
        field(body(), "body", 4000),
    )
    return record, 201


@app.patch("/api/forums/<int:thread_id>")
@authenticated("DOCENTE", *ADMIN)
def forum_close(thread_id):
    thread_access(thread_id, lock=True)
    closed = body().get("closed")
    if type(closed) is not bool:
        abort(400, "Selecciona el estado de la conversación.")
    db().execute("UPDATE forum_threads SET closed=? WHERE id=?", closed, thread_id)
    audit("FORUM_CLOSED" if closed else "FORUM_REOPENED", "THREAD", thread_id)
    return {"ok": True}


@app.post("/api/forums/<int:thread_id>/posts/<int:post_id>/report")
@authenticated("DOCENTE", "ESTUDIANTE")
def forum_report(thread_id, post_id):
    thread_access(thread_id, lock=True)
    if not one(
        db(),
        "SELECT id FROM forum_posts WHERE thread_id=? AND id=? AND hidden=0",
        thread_id,
        post_id,
    ):
        abort(404, "Mensaje no disponible.")
    if one(
        db(),
        "SELECT id FROM forum_reports WHERE post_id=? AND reporter_id=?",
        post_id,
        g.user["id"],
    ):
        abort(409, "Ya reportaste este mensaje.")
    db().execute(
        "INSERT INTO forum_reports(post_id,reporter_id,reason) VALUES (?,?,?)",
        post_id,
        g.user["id"],
        field(body(), "reason", 500),
    )
    audit("FORUM_REPORTED", "POST", post_id)
    return {"ok": True}, 201


@app.patch("/api/forums/<int:thread_id>/posts/<int:post_id>")
@authenticated("DOCENTE", *ADMIN)
def forum_moderate(thread_id, post_id):
    thread_access(thread_id, lock=True)
    if not one(
        db(),
        "SELECT id FROM forum_posts WHERE thread_id=? AND id=?",
        thread_id,
        post_id,
    ):
        abort(404, "Mensaje no disponible.")
    decision = choice(body(), "decision", ("OCULTAR", "MOSTRAR", "RESOLVER"))
    if decision != "RESOLVER":
        db().execute(
            "UPDATE forum_posts SET hidden=? WHERE id=?", decision == "OCULTAR", post_id
        )
    db().execute(
        "UPDATE forum_reports SET resolved_at=SYSUTCDATETIME(),resolved_by=? WHERE post_id=? AND resolved_at IS NULL",
        g.user["id"],
        post_id,
    )
    audit("FORUM_MODERATED", "POST", post_id, decision=decision)
    return {"ok": True}


@app.get("/api/attendance")
@authenticated()
def attendance_list():
    condition, params = scope()
    own = "AND a.student_id=?" if g.user["role"] == "ESTUDIANTE" else ""
    followup = (
        rows(
            db(),
            f"""SELECT c.title AS course_title,u.full_name AS student_name,COUNT(*) AS absences
        FROM attendance_records a JOIN courses c ON c.id=a.course_id JOIN users u ON u.id=a.student_id
        WHERE ({condition}) AND a.status='AUSENTE' AND a.class_date>=DATEADD(day,-30,CONVERT(date,GETDATE()))
        GROUP BY c.title,u.full_name HAVING COUNT(*)>=2 ORDER BY absences DESC""",
            *params,
        )
        if g.user["role"] == "DOCENTE"
        else []
    )
    return {
        "followup": followup,
        "records": rows(
            db(),
            f"""SELECT TOP (500) a.*,c.title AS course_title,u.full_name AS student_name
        FROM attendance_records a JOIN courses c ON c.id=a.course_id JOIN users u ON u.id=a.student_id
        WHERE ({condition}) {own} ORDER BY a.class_date DESC,c.title,u.full_name""",
            *params,
            *((g.user["id"],) if own else ()),
        ),
        "courses": course_list(),
    }


@app.post("/api/attendance")
@authenticated("DOCENTE")
def attendance_mark():
    values = body()
    course_id = number(values, "courseId")
    course(course_id, edit=True)
    student_id = number(values, "studentId")
    if not one(
        db(),
        "SELECT id FROM enrollments WHERE course_id=? AND student_id=?",
        course_id,
        student_id,
    ):
        abort(404, "Estudiante no matriculado.")
    try:
        class_date = date.fromisoformat(field(values, "classDate", 10))
    except ValueError:
        abort(400, "Selecciona una fecha válida.")
    if class_date > date.today():
        abort(400, "La asistencia no puede registrarse para una fecha futura.")
    status = choice(values, "status", ("PRESENTE", "AUSENTE", "JUSTIFICADA"))
    db().execute(
        """IF EXISTS (SELECT 1 FROM attendance_records WITH (UPDLOCK,HOLDLOCK)
        WHERE course_id=? AND student_id=? AND class_date=?)
        UPDATE attendance_records SET status=?,marked_by=?,updated_at=SYSUTCDATETIME() WHERE course_id=? AND student_id=? AND class_date=?
        ELSE INSERT INTO attendance_records(course_id,student_id,class_date,status,marked_by) VALUES (?,?,?,?,?)""",
        course_id,
        student_id,
        class_date,
        status,
        g.user["id"],
        course_id,
        student_id,
        class_date,
        course_id,
        student_id,
        class_date,
        status,
        g.user["id"],
    )
    audit(
        "ATTENDANCE_MARKED",
        "COURSE",
        course_id,
        student_id=student_id,
        class_date=str(class_date),
        status=status,
    )
    return {"ok": True}


@app.get("/api/quizzes")
@authenticated()
def quizzes_list():
    condition, params = scope()
    return {
        "quizzes": rows(
            db(),
            f"""SELECT TOP (200) q.*,c.title AS course_title,c.status AS course_status,
        IIF(q.closes_at>SYSUTCDATETIME(),1,0) AS is_open,
        (SELECT COUNT(*) FROM quiz_questions v WHERE v.quiz_id=q.id) AS question_count
        FROM quizzes q JOIN courses c ON c.id=q.course_id WHERE {condition} ORDER BY q.closes_at DESC,q.id DESC""",
            *params,
        ),
        "courses": course_list(),
    }


def quiz_access(quiz_id, lock=False):
    hint = " WITH (UPDLOCK,HOLDLOCK)" if lock else ""
    quiz = one(
        db(),
        f"SELECT *,IIF(closes_at>SYSUTCDATETIME(),1,0) AS is_open FROM quizzes{hint} WHERE id=?",
        quiz_id,
    )
    if not quiz:
        abort(404, "Evaluación no disponible.")
    quiz["course_status"] = course(quiz["course_id"])["status"]
    return quiz


@app.post("/api/quizzes")
@authenticated("DOCENTE")
def quiz_create():
    values = body()
    course_id = number(values, "courseId")
    course(course_id, edit=True)
    questions = values.get("questions")
    if not isinstance(questions, list) or not 1 <= len(questions) <= 20:
        abort(400, "Ingresa entre 1 y 20 preguntas.")
    validated = []
    for question in questions:
        if (
            not isinstance(question, dict)
            or not isinstance(question.get("options"), list)
            or not 2 <= len(question["options"]) <= 5
        ):
            abort(400, "Cada pregunta requiere entre 2 y 5 opciones.")
        options = [
            field({"option": value}, "option", 400) for value in question["options"]
        ]
        if len(set(options)) != len(options):
            abort(400, "Las opciones deben ser diferentes.")
        correct = number(question, "correctIndex", minimum=0, maximum=len(options) - 1)
        validated.append(
            (
                field(question, "prompt", 1000),
                json.dumps(options, ensure_ascii=False),
                correct,
            )
        )
    try:
        closes = datetime.fromisoformat(field(values, "closesAt", 32))
        if closes.tzinfo is not None:
            raise ValueError()
    except ValueError:
        abort(400, "Selecciona una fecha de cierre válida.")
    if (
        one(
            db(),
            "SELECT IIF(? > SYSUTCDATETIME() AND ? < DATEADD(day,365,SYSUTCDATETIME()),1,0) AS valid",
            closes,
            closes,
        )["valid"]
        != 1
    ):
        abort(400, "Selecciona una fecha futura dentro del próximo año.")
    quiz = one(
        db(),
        """INSERT INTO quizzes(course_id,created_by,title,instructions,closes_at)
        OUTPUT INSERTED.id VALUES (?,?,?,?,?)""",
        course_id,
        g.user["id"],
        field(values, "title", 200),
        field(values, "instructions", 2000, False),
        closes,
    )
    for position, (prompt, options, correct) in enumerate(validated, 1):
        db().execute(
            "INSERT INTO quiz_questions(quiz_id,position,prompt,options_json,correct_index) VALUES (?,?,?,?,?)",
            quiz["id"],
            position,
            prompt,
            options,
            correct,
        )
    audit("QUIZ_PUBLISHED", "QUIZ", quiz["id"], question_count=len(validated))
    return quiz, 201


@app.get("/api/quizzes/<int:quiz_id>")
@authenticated()
def quiz_detail(quiz_id):
    quiz = quiz_access(quiz_id)
    student = g.user["role"] == "ESTUDIANTE"
    question_rows = rows(
        db(),
        "SELECT id,position,prompt,options_json,correct_index FROM quiz_questions WHERE quiz_id=? ORDER BY position",
        quiz_id,
    )
    for question in question_rows:
        question["options"] = json.loads(question.pop("options_json"))
        if student and quiz["is_open"]:
            question.pop("correct_index")
    attempts = rows(
        db(),
        f"""SELECT a.*,u.full_name AS student_name FROM quiz_attempts a JOIN users u ON u.id=a.student_id
        WHERE a.quiz_id=? {"AND a.student_id=?" if student else ""} ORDER BY a.submitted_at DESC""",
        quiz_id,
        *((g.user["id"],) if student else ()),
    )
    if student and not attempts and not quiz["is_open"]:
        question_rows = []
    return {"quiz": quiz, "questions": question_rows, "attempts": attempts}


@app.post("/api/quizzes/<int:quiz_id>/submit")
@authenticated("ESTUDIANTE")
def quiz_submit(quiz_id):
    quiz = quiz_access(quiz_id, lock=True)
    if not quiz["is_open"]:
        abort(409, "La evaluación está cerrada.")
    if one(
        db(),
        "SELECT id FROM quiz_attempts WHERE quiz_id=? AND student_id=?",
        quiz_id,
        g.user["id"],
    ):
        abort(409, "Ya enviaste tu intento.")
    answers = body().get("answers")
    questions = rows(
        db(),
        "SELECT id,options_json,correct_index FROM quiz_questions WHERE quiz_id=? ORDER BY position",
        quiz_id,
    )
    if not isinstance(answers, dict) or set(answers) != {
        str(q["id"]) for q in questions
    }:
        abort(400, "Responde todas las preguntas.")
    correct = 0
    for question in questions:
        index = answers[str(question["id"])]
        if type(index) is not int or not 0 <= index < len(
            json.loads(question["options_json"])
        ):
            abort(400, "Respuesta no válida.")
        correct += int(index == question["correct_index"])
    attempt = one(
        db(),
        """INSERT INTO quiz_attempts(quiz_id,student_id,correct_count,question_count)
        OUTPUT INSERTED.id VALUES (?,?,?,?)""",
        quiz_id,
        g.user["id"],
        correct,
        len(questions),
    )
    for question in questions:
        db().execute(
            "INSERT INTO quiz_answers(attempt_id,question_id,selected_index) VALUES (?,?,?)",
            attempt["id"],
            question["id"],
            answers[str(question["id"])],
        )
    audit("QUIZ_SUBMITTED", "QUIZ", quiz_id, attempt_id=attempt["id"])
    return {"correct_count": correct, "question_count": len(questions)}, 201


def enrollment_preview(raw, lock=False):
    import csv

    try:
        parsed = list(csv.reader(io.StringIO(raw), strict=True))
    except csv.Error:
        abort(400, "Revisa el formato CSV.")
    if (
        not parsed
        or parsed[0] != ["course_code", "student_email"]
        or not 2 <= len(parsed) <= 101
    ):
        abort(400, "Usa encabezados course_code,student_email y entre 1 y 100 filas.")
    results = []
    seen = set()
    hint = " WITH (UPDLOCK,HOLDLOCK)" if lock else ""
    for index, line in enumerate(parsed[1:], 2):
        if len(line) != 2:
            abort(400, f"Fila {index}: se requieren dos columnas.")
        code = field({"code": line[0]}, "code", 50)
        email = valid_email({"email": line[1]})
        course_row = one(
            db(),
            f"SELECT id,title FROM courses{hint} WHERE code=? AND status='ACTIVE'",
            code,
        )
        student = one(
            db(),
            f"SELECT id,full_name FROM users{hint} WHERE email=? AND role='ESTUDIANTE' AND status='ACTIVE'",
            email,
        )
        if not course_row or not student:
            abort(400, f"Fila {index}: curso activo o estudiante activo no encontrado.")
        key = (course_row["id"], student["id"])
        if key in seen:
            abort(400, f"Fila {index}: matrícula duplicada en el archivo.")
        seen.add(key)
        existing = one(
            db(),
            f"SELECT id FROM enrollments{hint} WHERE course_id=? AND student_id=?",
            *key,
        )
        results.append(
            {
                "courseId": key[0],
                "studentId": key[1],
                "course": course_row["title"],
                "student": student["full_name"],
                "existing": bool(existing),
            }
        )
    return results


@app.post("/api/admin/enrollments/preview")
@authenticated(*ADMIN)
def enrollment_check():
    raw = field(body(), "csv", 40000)
    return {
        "rows": enrollment_preview(raw),
        "digest": hashlib.sha256(raw.encode()).hexdigest(),
    }


@app.post("/api/admin/enrollments/import")
@authenticated(*ADMIN, recent=True)
def enrollment_import():
    values = body()
    raw = field(values, "csv", 40000)
    if field(values, "digest", 64) != hashlib.sha256(raw.encode()).hexdigest():
        abort(409, "Vuelve a revisar el archivo antes de importar.")
    result = enrollment_preview(raw, lock=True)
    added = 0
    for item in result:
        if not item["existing"]:
            record = one(
                db(),
                "INSERT INTO enrollments(course_id,student_id) OUTPUT INSERTED.id VALUES (?,?)",
                item["courseId"],
                item["studentId"],
            )
            audit(
                "ENROLLMENT_IMPORTED",
                "ENROLLMENT",
                record["id"],
                course_id=item["courseId"],
                student_id=item["studentId"],
            )
            added += 1
    audit("ENROLLMENT_IMPORT", "BATCH", added, existing=len(result) - added)
    return {"added": added, "existing": len(result) - added}


@app.get("/api/grades/export")
@authenticated("DOCENTE", *ADMIN)
def grades_export():
    import csv

    condition, params = scope()
    records = rows(
        db(),
        f"""SELECT c.title AS course,a.title AS assignment,u.full_name AS student,
        s.score,a.max_score FROM submissions s JOIN assignments a ON a.id=s.assignment_id
        JOIN courses c ON c.id=a.course_id JOIN users u ON u.id=s.student_id
        WHERE ({condition}) AND s.score IS NOT NULL ORDER BY c.title,a.title,u.full_name""",
        *params,
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["curso", "actividad", "estudiante", "nota", "maximo"])
    for record in records:
        values = [
            record[key]
            for key in ("course", "assignment", "student", "score", "max_score")
        ]
        writer.writerow(
            [
                "'" + value
                if isinstance(value, str)
                and value.lstrip().startswith(("=", "+", "-", "@"))
                else value
                for value in values
            ]
        )
    audit("GRADES_EXPORTED", "EXPORT", len(records))
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="savia-calificaciones.csv",
        max_age=0,
    )


def academic_events():
    condition, params = scope()
    student = g.user["role"] == "ESTUDIANTE"
    accepted = (
        """AND EXISTS (SELECT 1 FROM tutoring_requests r WHERE r.slot_id=s.id
        AND r.student_id=? AND r.status IN ('ACEPTADA','ASISTIO','AUSENTE'))"""
        if student
        else ""
    )
    tutors = rows(
        db(),
        f"""SELECT s.id,s.course_id,s.topic AS title,s.starts_at AS scheduled_at,c.title AS course_title,
        'TUTORING' AS kind,CONVERT(date,DATEADD(hour,-5,s.starts_at)) AS due_date FROM tutoring_slots s
        JOIN courses c ON c.id=s.course_id WHERE ({condition}) {accepted} AND c.status='ACTIVE' AND s.cancelled_at IS NULL ORDER BY s.starts_at""",
        *params,
        *((g.user["id"],) if student else ()),
    )
    quizzes = rows(
        db(),
        f"""SELECT q.id,q.course_id,q.title,q.closes_at AS scheduled_at,c.title AS course_title,
        'QUIZ' AS kind,CONVERT(date,DATEADD(hour,-5,q.closes_at)) AS due_date FROM quizzes q
        JOIN courses c ON c.id=q.course_id WHERE ({condition}) AND c.status='ACTIVE' ORDER BY q.closes_at""",
        *params,
    )
    return sorted(tutors + quizzes, key=lambda item: item["scheduled_at"])


@app.patch("/api/tutoring/<int:slot_id>/requests/<int:request_id>/followup")
@authenticated("DOCENTE")
def tutoring_followup(slot_id, request_id):
    slot = tutoring_slot(slot_id)
    if (
        slot["teacher_id"] != g.user["id"]
        or not slot["finished"]
        or slot["cancelled_at"]
    ):
        abort(403, "Registra acuerdos tras finalizar la tutoría correspondiente.")
    item = one(
        db(),
        "SELECT id,status FROM tutoring_requests WHERE id=? AND slot_id=?",
        request_id,
        slot_id,
    )
    if not item:
        abort(404, "Solicitud no disponible.")
    if item["status"] != "ASISTIO":
        abort(409, "Confirma primero la asistencia.")
    db().execute(
        """UPDATE tutoring_requests SET followup=?,followup_at=SYSUTCDATETIME() WHERE id=?""",
        field(body(), "followup", 2000),
        request_id,
    )
    audit("TUTORING_FOLLOWUP", "TUTORING_REQUEST", request_id)
    return {"ok": True}


def message_contacts():
    if g.user["role"] == "ESTUDIANTE":
        return rows(
            db(),
            """SELECT c.id AS course_id,c.title AS course_title,u.id AS recipient_id,u.full_name AS recipient_name
            FROM enrollments e JOIN courses c ON c.id=e.course_id JOIN users u ON u.id=c.teacher_id
            WHERE e.student_id=? AND c.status='ACTIVE' AND u.status='ACTIVE' AND u.role='DOCENTE'
            ORDER BY c.title,u.full_name""",
            g.user["id"],
        )
    if g.user["role"] == "DOCENTE":
        return rows(
            db(),
            """SELECT c.id AS course_id,c.title AS course_title,u.id AS recipient_id,u.full_name AS recipient_name
            FROM courses c JOIN enrollments e ON e.course_id=c.id JOIN users u ON u.id=e.student_id
            WHERE c.teacher_id=? AND c.status='ACTIVE' AND u.status='ACTIVE' AND u.role='ESTUDIANTE'
            ORDER BY c.title,u.full_name""",
            g.user["id"],
        )
    return []


def unread_messages():
    condition, params = scope()
    return one(
        db(),
        f"""SELECT COUNT(*) AS total FROM course_messages m JOIN courses c ON c.id=m.course_id
        WHERE ({condition}) AND m.recipient_id=? AND m.read_at IS NULL""",
        *params,
        g.user["id"],
    )["total"]


@app.get("/api/messages")
@authenticated("DOCENTE", "ESTUDIANTE")
def messages_list():
    condition, params = scope()
    return {
        "messages": rows(
            db(),
            f"""SELECT TOP (200) m.*,c.title AS course_title,s.full_name AS sender_name,r.full_name AS recipient_name
        FROM course_messages m JOIN courses c ON c.id=m.course_id JOIN users s ON s.id=m.sender_id JOIN users r ON r.id=m.recipient_id
        WHERE ({condition}) AND (m.sender_id=? OR m.recipient_id=?) ORDER BY m.id DESC""",
            *params,
            g.user["id"],
            g.user["id"],
        ),
        "contacts": message_contacts(),
    }


@app.post("/api/messages")
@authenticated("DOCENTE", "ESTUDIANTE")
def message_send():
    values = body()
    course_id = number(values, "courseId")
    recipient = number(values, "recipientId")
    course(course_id)
    if not any(
        item["course_id"] == course_id and item["recipient_id"] == recipient
        for item in message_contacts()
    ):
        abort(404, "Destinatario no disponible en el curso.")
    record = one(
        db(),
        """INSERT INTO course_messages(course_id,sender_id,recipient_id,body)
        OUTPUT INSERTED.id VALUES (?,?,?,?)""",
        course_id,
        g.user["id"],
        recipient,
        field(values, "body", 4000),
    )
    audit("COURSE_MESSAGE_SENT", "MESSAGE", record["id"])
    return record, 201


def received_message(message_id):
    item = one(
        db(),
        "SELECT * FROM course_messages WITH (UPDLOCK,HOLDLOCK) WHERE id=? AND recipient_id=?",
        message_id,
        g.user["id"],
    )
    if not item:
        abort(404, "Mensaje no disponible.")
    course(item["course_id"])
    return item


@app.patch("/api/messages/<int:message_id>/read")
@authenticated("DOCENTE", "ESTUDIANTE")
def message_read(message_id):
    received_message(message_id)
    db().execute(
        "UPDATE course_messages SET read_at=SYSUTCDATETIME() WHERE id=? AND read_at IS NULL",
        message_id,
    )
    return {"ok": True}


@app.post("/api/messages/<int:message_id>/report")
@authenticated("DOCENTE", "ESTUDIANTE")
def message_report(message_id):
    received_message(message_id)
    if one(
        db(),
        "SELECT id FROM message_reports WHERE message_id=? AND reporter_id=?",
        message_id,
        g.user["id"],
    ):
        abort(409, "Ya reportaste este mensaje.")
    record = one(
        db(),
        "INSERT INTO message_reports(message_id,reporter_id,reason) OUTPUT INSERTED.id VALUES (?,?,?)",
        message_id,
        g.user["id"],
        field(body(), "reason", 500),
    )
    audit("COURSE_MESSAGE_REPORTED", "MESSAGE", message_id)
    return record, 201


@app.get("/api/messages/reports")
@authenticated(*ADMIN)
def message_reports():
    return {
        "reports": rows(
            db(),
            """SELECT TOP (200) r.id,r.reason,r.created_at,r.resolved_at,m.body,
        c.title AS course_title,s.full_name AS sender_name,u.full_name AS recipient_name FROM message_reports r
        JOIN course_messages m ON m.id=r.message_id JOIN courses c ON c.id=m.course_id
        JOIN users s ON s.id=m.sender_id JOIN users u ON u.id=m.recipient_id ORDER BY r.id DESC""",
        )
    }


@app.patch("/api/messages/reports/<int:report_id>")
@authenticated(*ADMIN)
def message_report_resolve(report_id):
    report = one(
        db(),
        "SELECT id FROM message_reports WITH (UPDLOCK,HOLDLOCK) WHERE id=? AND resolved_at IS NULL",
        report_id,
    )
    if not report:
        abort(404, "Reporte no disponible.")
    db().execute(
        "UPDATE message_reports SET resolved_at=SYSUTCDATETIME(),resolved_by=? WHERE id=?",
        g.user["id"],
        report_id,
    )
    audit("COURSE_MESSAGE_REPORT_RESOLVED", "REPORT", report_id)
    return {"ok": True}


@app.get("/api/quizzes/bank/<int:course_id>")
@authenticated("DOCENTE")
def question_bank(course_id):
    course(course_id, edit=True)
    questions = rows(
        db(),
        """SELECT TOP (200) v.prompt,v.options_json,v.correct_index,q.title AS quiz_title
        FROM quiz_questions v JOIN quizzes q ON q.id=v.quiz_id WHERE q.course_id=? ORDER BY q.id DESC,v.position""",
        course_id,
    )
    for question in questions:
        question["options"] = json.loads(question.pop("options_json"))
    return {"questions": questions}
