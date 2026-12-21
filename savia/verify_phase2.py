"""Prueba de integración de identidad en una base SQL Server temporal y aislada."""

import os
import re
import secrets
import time
from pathlib import Path
import pyodbc
from cryptography.fernet import Fernet
from database import connection, one
from migrate import migrate
import app as mod
from identity import totp_value, totp_counter

base = os.environ.get("SAVIA_TEST_SQL_CONNECTION", "").rstrip(";")
if not base or re.search(r"(?:^|;)\s*(Database|Initial Catalog)\s*=", base, re.I):
    raise RuntimeError(
        "Configura SAVIA_TEST_SQL_CONNECTION sin una base de datos. Se creara una base de prueba temporal."
    )
base += ";Database="
name = "SaviaPhase2Test_" + secrets.token_hex(5)
admin_conn = pyodbc.connect(base + "master", autocommit=True)
created = False
try:
    admin_conn.execute(f"CREATE DATABASE [{name}]")
    created = True
    os.environ["SAVIA_SQL_CONNECTION"] = base + name
    os.environ["SAVIA_MFA_KEY"] = Fernet.generate_key().decode("ascii")
    os.environ["SAVIA_INSECURE_LOCAL"] = "1"
    os.environ["SAVIA_SMTP_HOST"] = "test.invalid"
    os.environ["SAVIA_SMTP_FROM"] = "savia@example.test"
    os.environ["SAVIA_PUBLIC_URL"] = "https://savia.example.test"
    mail = []
    mod.queue_mail = lambda recipient, subject, content: mail.append(
        (recipient, subject, content)
    )
    with connection() as db:
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        migrate(db)
        migrate(db)
        for email, role in [
            ("super@example.test", "SUPERADMIN"),
            ("admin@example.test", "ADMINISTRATIVO"),
            ("teacher@example.test", "DOCENTE"),
            ("student@example.test", "ESTUDIANTE"),
            ("other@example.test", "ESTUDIANTE"),
        ]:
            db.execute(
                "INSERT INTO users(full_name,email,password_hash,role) VALUES (?,?,?,?)",
                email,
                email,
                mod.hash_password("TestingPlus!123"),
                role,
            )
        teacher = one(db, "SELECT id FROM users WHERE email='teacher@example.test'")[
            "id"
        ]
        student = one(db, "SELECT id FROM users WHERE email='student@example.test'")[
            "id"
        ]
        for category in ("A", "B"):
            db.execute(
                "INSERT INTO courses(code,title,description,category,period,teacher_id) VALUES (?,?,?,?,?,?)",
                category,
                category,
                "Test",
                "Test",
                "2026",
                teacher,
            )
        own = one(db, "SELECT id FROM courses WHERE code='A'")["id"]
        other = one(db, "SELECT id FROM courses WHERE code='B'")["id"]
        db.execute(
            "INSERT INTO enrollments(course_id,student_id) VALUES (?,?)", own, student
        )
    assert totp_counter("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", "287082", now=59) == 1

    def ok(res, expected=200):
        assert res.status_code == expected, (
            res.status_code,
            res.get_json() if res.is_json else "no JSON",
        )
        return res.get_json()

    def login(client, email, password="TestingPlus!123"):
        return ok(
            client.post("/api/auth/login", json={"email": email, "password": password})
        )

    def enroll(client, email):
        challenge = login(client, email)
        assert challenge["mfaRequired"] and challenge["enrollmentRequired"]
        assert challenge["setupQr"] and all(
            len(row) == len(challenge["setupQr"]) for row in challenge["setupQr"]
        )
        assert client.get("/api/auth/me").status_code == 401
        bad = client.post(
            "/api/auth/mfa/verify",
            json={"challenge": challenge["challenge"], "code": "invalido"},
        )
        assert bad.status_code == 400
        seed = challenge["setupKey"]
        result = ok(
            client.post(
                "/api/auth/mfa/verify",
                json={
                    "challenge": challenge["challenge"],
                    "code": totp_value(seed, int(time.time()) // 30),
                },
            )
        )
        assert len(result["recoveryCodes"]) == 10 and result["user"]["mfa_enabled"]
        return seed, result

    def hdr(result):
        return {"X-SAVIA-CSRF": result["csrfToken"]}

    def link(purpose):
        return re.search("#" + purpose + "=([A-Za-z0-9_-]+)", mail[-1][2]).group(1)

    supervisor = mod.app.test_client()
    admin = mod.app.test_client()
    teacher_client = mod.app.test_client()
    student_client = mod.app.test_client()
    super_seed, super_result = enroll(supervisor, "super@example.test")
    admin_seed, admin_result = enroll(admin, "admin@example.test")
    teacher_result = login(teacher_client, "teacher@example.test")
    student_result = login(student_client, "student@example.test")
    overview = ok(supervisor.get("/api/security/overview"))
    assert len(overview["privilegedAccounts"]) == 2 and all(
        x["mfa_enabled"] for x in overview["privilegedAccounts"]
    )
    assert admin.get("/api/security/overview").status_code == 403
    assert student_client.get("/api/admin/users").status_code == 403
    assert student_client.get(f"/api/courses/{other}").status_code == 404
    assert len(ok(student_client.get("/api/courses"))["courses"]) == 1
    assert (
        teacher_client.post(
            "/api/courses", headers=hdr(teacher_result), json={}
        ).status_code
        == 403
    )
    assert admin.post("/api/admin/users", json={}).status_code == 403
    with connection() as db:
        db.execute(
            "UPDATE sessions SET reauthenticated_at=DATEADD(minute,-10,SYSUTCDATETIME()) WHERE user_id=?",
            admin_result["user"]["id"],
        )
    dummy = {
        "fullName": "Prueba",
        "email": "created@example.test",
        "password": "TestingPlus!123",
        "department": "",
        "role": "ESTUDIANTE",
    }
    assert (
        admin.post(
            "/api/admin/users", headers=hdr(admin_result), json=dummy
        ).status_code
        == 428
    )
    reauth = ok(
        admin.post(
            "/api/auth/reauth",
            headers=hdr(admin_result),
            json={
                "password": "TestingPlus!123",
                "code": totp_value(admin_seed, int(time.time()) // 30 + 1),
            },
        )
    )
    assert reauth["csrfToken"] != admin_result["csrfToken"]
    assert (
        admin.post(
            "/api/admin/users", headers=hdr(admin_result), json=dummy
        ).status_code
        == 403
    )
    ok(admin.post("/api/admin/users", headers=hdr(reauth), json=dummy), 201)
    codes = admin_result["recoveryCodes"]
    ok(admin.post("/api/auth/logout", headers=hdr(reauth)))
    challenge = login(admin, "admin@example.test")
    assert challenge["mfaRequired"] and not challenge["enrollmentRequired"]
    backed = ok(
        admin.post(
            "/api/auth/mfa/verify",
            json={"challenge": challenge["challenge"], "code": codes[0]},
        )
    )
    ok(admin.post("/api/auth/logout", headers=hdr(backed)))
    challenge = login(admin, "admin@example.test")
    assert (
        admin.post(
            "/api/auth/mfa/verify",
            json={"challenge": challenge["challenge"], "code": codes[0]},
        ).status_code
        == 400
    )
    assert (
        admin.post(
            "/api/auth/mfa/verify",
            json={
                "challenge": challenge["challenge"],
                "code": totp_value(admin_seed, int(time.time()) // 30),
            },
        ).status_code
        == 400
    )
    backed = ok(
        admin.post(
            "/api/auth/mfa/verify",
            json={"challenge": challenge["challenge"], "code": codes[1]},
        )
    )
    assert ok(admin.get("/api/auth/identity"))["recoveryRemaining"] == 8
    ok(student_client.post("/api/auth/email/request", headers=hdr(student_result)))
    token = link("verify")
    ok(student_client.post("/api/auth/email/confirm", json={"token": token}))
    assert (
        student_client.post(
            "/api/auth/email/confirm", json={"token": token}
        ).status_code
        == 400
    )
    assert ok(student_client.get("/api/auth/identity"))["emailVerified"]
    public = mod.app.test_client()
    ok(public.post("/api/auth/reset/request", json={"email": "student@example.test"}))
    token = link("reset")
    ok(
        public.post(
            "/api/auth/reset/confirm",
            json={"token": token, "password": "ChangedPass!123"},
        )
    )
    assert student_client.get("/api/auth/me").status_code == 401
    additional_clients = [mod.app.test_client() for _ in range(6)]
    for client in additional_clients:
        login(client, "student@example.test", "ChangedPass!123")
    assert additional_clients[0].get("/api/auth/me").status_code == 401
    assert additional_clients[-1].get("/api/auth/me").status_code == 200
    with connection() as db:
        count = one(
            db,
            "SELECT COUNT(*) AS total FROM sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>SYSUTCDATETIME()",
            student_result["user"]["id"],
        )
        assert count["total"] == 5
    assert (
        public.post(
            "/api/auth/reset/confirm",
            json={"token": token, "password": "ChangedPass!123"},
        ).status_code
        == 400
    )
    student_result = login(student_client, "student@example.test", "ChangedPass!123")
    ok(admin.post("/api/auth/email/request", headers=hdr(backed)))
    token = link("verify")
    ok(public.post("/api/auth/email/confirm", json={"token": token}))
    ok(public.post("/api/auth/reset/request", json={"email": "admin@example.test"}))
    token = link("reset")
    assert (
        public.post(
            "/api/auth/reset/confirm",
            json={"token": token, "password": "ChangedPass!123"},
        ).status_code
        == 400
    )
    ok(
        public.post(
            "/api/auth/reset/confirm",
            json={"token": token, "password": "ChangedPass!123", "code": codes[2]},
        )
    )
    assert admin.get("/api/auth/me").status_code == 401
    with connection() as db:
        db.execute(
            "UPDATE sessions SET last_seen_at=DATEADD(minute,-31,SYSUTCDATETIME()) WHERE user_id=?",
            student_result["user"]["id"],
        )
    assert student_client.get("/api/auth/me").status_code == 401
    new_client = mod.app.test_client()
    challenge = login(new_client, "admin@example.test", "ChangedPass!123")
    backed = ok(
        new_client.post(
            "/api/auth/mfa/verify",
            json={"challenge": challenge["challenge"], "code": codes[3]},
        )
    )
    replacement = ok(
        new_client.post(
            "/api/auth/mfa/replace",
            headers=hdr(backed),
            json={"currentPassword": "ChangedPass!123", "code": codes[4]},
        )
    )
    assert replacement["enrollmentRequired"]
    new_admin = ok(
        new_client.post(
            "/api/auth/mfa/verify",
            json={
                "challenge": replacement["challenge"],
                "code": totp_value(replacement["setupKey"], int(time.time()) // 30),
            },
        )
    )
    assert len(new_admin["recoveryCodes"]) == 10
    assert ok(new_client.get("/api/auth/identity"))["recoveryRemaining"] == 10
    with connection() as db:
        teacher_session = one(
            db,
            "SELECT TOP 1 id FROM sessions WHERE user_id=? AND revoked_at IS NULL",
            teacher_result["user"]["id"],
        )["id"]
    ok(
        supervisor.delete(
            f"/api/security/sessions/{teacher_session}", headers=hdr(super_result)
        )
    )
    assert teacher_client.get("/api/auth/me").status_code == 401
    print(
        "OK: migracion aplicada dos veces, MFA, QR, TOTP/replay, respaldo unico, roles, IDOR, CSRF, reautenticacion, correo, reset con MFA, inactividad, limite de sesiones, reemplazo de MFA y revocacion de Seguridad."
    )
finally:
    if created:
        admin_conn.execute(
            f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
        )
        admin_conn.execute(f"DROP DATABASE [{name}]")
    admin_conn.close()
