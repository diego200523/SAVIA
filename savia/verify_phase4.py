"""Verifica métricas, alertas y protección de auditoría en una base aislada."""

import os
import re
import secrets
import time
from pathlib import Path

import pyodbc
from cryptography.fernet import Fernet

import app as mod
from database import connection, one
from identity import totp_value
from maintenance import maintain
from migrate import migrate
from observability import record_request


def assert_status(response, expected):
    assert response.status_code == expected, (response.status_code, response.get_json())
    return response.get_json()


def login_privileged(client, email):
    challenge = assert_status(
        client.post(
            "/api/auth/login", json={"email": email, "password": "FixturePass!2026"}
        ),
        200,
    )
    result = assert_status(
        client.post(
            "/api/auth/mfa/verify",
            json={
                "challenge": challenge["challenge"],
                "code": totp_value(challenge["setupKey"], int(time.time()) // 30),
            },
        ),
        200,
    )
    return {"X-SAVIA-CSRF": result["csrfToken"]}


def main():
    settings = os.environ.get("SAVIA_TEST_SQL_CONNECTION", "").rstrip(";")
    if not settings or re.search(
        r"(?:^|;)\s*(Database|Initial Catalog)\s*=", settings, re.I
    ):
        raise RuntimeError("Configura SAVIA_TEST_SQL_CONNECTION sin seleccionar base.")
    base = settings + ";Database="
    name = "SaviaPhase4Test_" + secrets.token_hex(5)
    master = pyodbc.connect(base + "master", autocommit=True)
    created = False
    try:
        master.execute(f"CREATE DATABASE [{name}]")
        created = True
        os.environ["SAVIA_SQL_CONNECTION"] = base + name
        os.environ["SAVIA_MFA_KEY"] = Fernet.generate_key().decode()
        os.environ["SAVIA_INSECURE_LOCAL"] = "1"
        with connection() as db:
            db.execute(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            )
            migrate(db)
            for address, role in (
                ("super@example.test", "SUPERADMIN"),
                ("admin@example.test", "ADMINISTRATIVO"),
            ):
                db.execute(
                    "INSERT INTO users(full_name,email,password_hash,role) VALUES (?,?,?,?)",
                    address,
                    address,
                    mod.hash_password("FixturePass!2026"),
                    role,
                )
        superadmin, admin, public = (mod.app.test_client() for _ in range(3))
        super_headers = login_privileged(superadmin, "super@example.test")
        login_privileged(admin, "admin@example.test")
        for _ in range(5):
            assert_status(
                public.post(
                    "/api/auth/login",
                    json={
                        "email": "unknown@example.test",
                        "password": "FicticiaNoValida",
                    },
                ),
                401,
            )
        for _ in range(3):
            assert_status(admin.get("/api/security/overview"), 403)
        for _ in range(3):
            record_request("/api/health", "GET", 503, 50)
        record_request("/api/dashboard", "GET", 200, 2000)
        for _ in range(10):
            record_request("/api/dashboard", "GET", 200, 2000)
        overview = assert_status(superadmin.get("/api/security/overview"), 200)
        categories = {item["category"] for item in overview["alerts"]}
        assert {"AUTH_FAILURES", "PRIVILEGE_DENIED", "API_ERRORS"} <= categories, (
            categories
        )
        assert overview["metrics"]["server_errors"] >= 3
        assert (
            overview["metrics"]["requests"] > 10 and overview["metrics"]["avg_ms"] >= 0
        )
        alert_id = next(
            item["id"]
            for item in overview["alerts"]
            if item["category"] == "AUTH_FAILURES"
        )
        assert_status(
            superadmin.post(
                f"/api/security/alerts/{alert_id}",
                headers=super_headers,
                json={"decision": "ACK"},
            ),
            200,
        )
        assert_status(
            superadmin.post(
                f"/api/security/alerts/{alert_id}",
                headers=super_headers,
                json={"decision": "RESOLVE"},
            ),
            200,
        )
        history = assert_status(
            superadmin.get("/api/security/audit?query=MFA_ENABLED&page=1"), 200
        )
        assert history["total"] == 2
        assert_status(admin.get("/api/security/audit"), 403)
        assert_status(
            superadmin.post(
                "/api/admin/users",
                headers=super_headers,
                json={
                    "fullName": "Prueba",
                    "email": "elevado@example.test",
                    "role": "ADMINISTRATIVO",
                    "department": "",
                    "password": "FixturePass!2026",
                },
            ),
            201,
        )
        updated = assert_status(superadmin.get("/api/security/overview"), 200)
        assert any(
            alert["category"] == "PRIVILEGE_CHANGE" for alert in updated["alerts"]
        )
        try:
            with connection() as db:
                db.execute("DELETE FROM audit_logs WHERE action='MFA_ENABLED'")
        except pyodbc.Error:
            pass
        else:
            raise AssertionError("Se permitió modificar la bitácora.")
        with connection() as db:
            db.execute(
                """INSERT INTO api_metrics VALUES (DATEADD(day,-31,SYSUTCDATETIME()),'/api/health','GET',200,1,1,1)"""
            )
            cleaned = maintain(db)
            assert cleaned["api_metrics"] == 1
            assert (
                one(
                    db,
                    "SELECT COUNT(*) AS total FROM audit_logs WHERE action='MFA_ENABLED'",
                )["total"]
                == 2
            )
        print(
            "OK: métricas, alertas, escalamiento, permisos, revisión, resolución, historial y retención."
        )
    finally:
        if created:
            master.execute(
                f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
            )
            master.execute(f"DROP DATABASE [{name}]")
        master.close()


if __name__ == "__main__":
    main()
