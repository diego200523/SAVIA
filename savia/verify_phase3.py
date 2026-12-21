"""Pruebas de archivos y API en una base SQL temporal, sin tocar datos reales."""

import io
import os
import re
import secrets
from pathlib import Path
from unittest.mock import patch

import pikepdf
import pyodbc

import app as mod
from database import connection, one
from file_security import MAX_PDF_BYTES, PDFRejected, ScanUnavailable, verify_pdf
from migrate import migrate


def make_pdf(active=False, encrypted=False, pages=1):
    buffer = io.BytesIO()
    with pikepdf.Pdf.new() as document:
        for _ in range(pages):
            document.add_blank_page()
        if active:
            document.Root.OpenAction = pikepdf.Dictionary(
                S=pikepdf.Name.JavaScript, JS=""
            )
        kwargs = (
            {"encryption": pikepdf.Encryption(owner="fixture", user="fixture")}
            if encrypted
            else {}
        )
        document.save(buffer, **kwargs)
    return buffer.getvalue()


def expect(response, status):
    assert response.status_code == status, (
        response.status_code,
        response.get_json() if response.is_json else response.content_type,
    )
    return response.get_json() if response.is_json else response


def login(client, email):
    result = expect(
        client.post(
            "/api/auth/login", json={"email": email, "password": "FixturePass!2026"}
        ),
        200,
    )
    return {"X-SAVIA-CSRF": result["csrfToken"]}


def upload(
    client,
    assignment,
    headers,
    payload,
    version=None,
    name="informe.pdf",
    mime="application/pdf",
):
    data = {"content": "Informe de prueba", "file": (io.BytesIO(payload), name, mime)}
    if version:
        data["version"] = version
    return client.post(
        f"/api/assignments/{assignment}/submit",
        headers=headers,
        data=data,
        content_type="multipart/form-data",
    )


def require_rejection(payload):
    try:
        verify_pdf(payload)
    except PDFRejected:
        return
    raise AssertionError("Se aceptó un documento que debía rechazarse.")


def main():
    base = os.environ.get("SAVIA_TEST_SQL_CONNECTION", "").rstrip(";")
    if not base or re.search(r"(?:^|;)\s*(Database|Initial Catalog)\s*=", base, re.I):
        raise RuntimeError(
            "Configura SAVIA_TEST_SQL_CONNECTION sin indicar base de datos."
        )
    base += ";Database="
    name = "SaviaPhase3Test_" + secrets.token_hex(5)
    master = pyodbc.connect(base + "master", autocommit=True)
    created = False
    try:
        master.execute(f"CREATE DATABASE [{name}]")
        created = True
        os.environ["SAVIA_SQL_CONNECTION"] = base + name
        os.environ["SAVIA_INSECURE_LOCAL"] = "1"
        valid = make_pdf()
        replacement = make_pdf(pages=2)
        assert verify_pdf(valid).digest
        require_rejection(b"%PDF-1.7\ncontenido falso\n%%EOF")
        require_rejection(make_pdf(active=True))
        require_rejection(make_pdf(encrypted=True))
        with patch("file_security.run_checked", return_value=2):
            try:
                verify_pdf(valid)
            except (ScanUnavailable, PDFRejected):
                pass
            else:
                raise AssertionError(
                    "Un análisis antimalware no satisfactorio permitió el archivo."
                )
        with connection() as db:
            db.execute(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            )
            migrate(db)
            migrate(db)
            assert one(db, "SELECT COUNT(*) AS total FROM schema_migrations")[
                "total"
            ] == len(list(Path(__file__).with_name("migrations").glob("*.sql")))
            password = mod.hash_password("FixturePass!2026")
            for email, role in [
                ("docente@example.test", "DOCENTE"),
                ("alumno@example.test", "ESTUDIANTE"),
                ("otro@example.test", "ESTUDIANTE"),
            ]:
                db.execute(
                    "INSERT INTO users(full_name,email,password_hash,role) VALUES (?,?,?,?)",
                    email,
                    email,
                    password,
                    role,
                )
            teacher_id = one(db, "SELECT id FROM users WHERE role='DOCENTE'")["id"]
            student_id = one(
                db, "SELECT id FROM users WHERE email='alumno@example.test'"
            )["id"]
            other_id = one(db, "SELECT id FROM users WHERE email='otro@example.test'")[
                "id"
            ]
            course = one(
                db,
                """INSERT INTO courses(code,title,description,category,period,teacher_id)
                OUTPUT INSERTED.id VALUES ('TST','Prueba','Prueba','Prueba','2026',?)""",
                teacher_id,
            )["id"]
            for student in (student_id, other_id):
                db.execute(
                    "INSERT INTO enrollments(course_id,student_id) VALUES (?,?)",
                    course,
                    student,
                )
            assignments = []
            for title in ("A", "B", "C", "D"):
                assignments.append(
                    one(
                        db,
                        """INSERT INTO assignments(course_id,title,instructions,due_date,max_score,created_by)
                    OUTPUT INSERTED.id VALUES (?,?, 'Prueba','2026-12-31',100,?)""",
                        course,
                        title,
                        teacher_id,
                    )["id"]
                )
            module = one(
                db,
                "INSERT INTO modules(course_id,title) OUTPUT INSERTED.id VALUES (?,'Módulo')",
                course,
            )["id"]
        student, other, teacher = (mod.app.test_client() for _ in range(3))
        student_headers = login(student, "alumno@example.test")
        other_headers = login(other, "otro@example.test")
        teacher_headers = login(teacher, "docente@example.test")
        public = mod.app.test_client()
        assert (
            "default-src 'none'" in public.get("/").headers["Content-Security-Policy"]
        )
        expect(
            public.post(
                "/api/auth/login",
                data='{"email":"x","email":"y"}',
                content_type="application/json",
            ),
            400,
        )
        expect(public.post("/api/auth/login", data="x", content_type="text/plain"), 415)
        expect(
            public.post(
                "/api/auth/login",
                data="x" * (mod.JSON_LIMIT + 1),
                content_type="application/json",
            ),
            413,
        )
        expect(
            public.post(
                "/api/auth/login", data='{"value":NaN}', content_type="application/json"
            ),
            400,
        )
        expect(
            teacher.post(
                f"/api/modules/{module}/lessons",
                headers=teacher_headers,
                json={
                    "title": "Prueba",
                    "contentType": "VIDEO",
                    "contentBody": "javascript:alert(1)",
                },
            ),
            400,
        )
        expect(
            teacher.post(
                f"/api/modules/{module}/lessons",
                headers=teacher_headers,
                json={
                    "title": "Prueba",
                    "contentType": "VIDEO",
                    "contentBody": "https://example.test/video",
                },
            ),
            201,
        )
        expect(
            student.post(
                f"/api/assignments/{assignments[0]}/submit",
                headers=student_headers,
                data={
                    "content": "X",
                    "attachmentUrl": "https://user:pass@example.test",
                },
            ),
            400,
        )
        expect(
            upload(student, assignments[0], student_headers, valid, mime="text/plain"),
            415,
        )
        expect(
            upload(student, assignments[0], student_headers, valid, name="archivo.exe"),
            422,
        )
        expect(
            upload(
                student, assignments[0], student_headers, b"x" * (MAX_PDF_BYTES + 1)
            ),
            413,
        )
        first = expect(upload(student, assignments[0], student_headers, valid), 201)[
            "id"
        ]
        initial = expect(student.get(f"/api/courses/{course}"), 200)["assignments"][0][
            "submissions"
        ][0]
        with connection() as db:
            stored = one(
                db,
                "SELECT file_storage_key,file_sha256,file_size,file_scan_status FROM submissions WHERE id=?",
                first,
            )
            assert re.fullmatch(r"[a-f0-9]{48}", stored["file_storage_key"])
            assert (
                stored["file_size"] == len(valid)
                and stored["file_scan_status"] == "CLEAN"
            )
            assert one(db, "SELECT COUNT(*) AS total FROM submissions")["total"] == 1
        expect(public.get(f"/api/submissions/{first}/file"), 401)
        expect(other.get(f"/api/submissions/{first}/file"), 404)
        expect(public.get("/static/" + stored["file_storage_key"] + ".pdf"), 404)
        download = expect(teacher.get(f"/api/submissions/{first}/file"), 200)
        assert download.data == valid and download.mimetype == "application/pdf"
        assert "attachment" in download.headers["Content-Disposition"]
        assert "no-store" in download.headers["Cache-Control"]
        assert "sandbox" in download.headers["Content-Security-Policy"]
        expect(
            upload(
                student,
                assignments[0],
                student_headers,
                b"%PDF-1.7\nmal\n%%EOF",
                initial["record_version"],
            ),
            422,
        )
        with connection() as db:
            assert (
                one(db, "SELECT file_sha256 FROM submissions WHERE id=?", first)[
                    "file_sha256"
                ]
                == stored["file_sha256"]
            )
        expect(
            upload(
                student,
                assignments[0],
                student_headers,
                replacement,
                initial["record_version"],
            ),
            201,
        )
        current = expect(student.get(f"/api/courses/{course}"), 200)["assignments"][0][
            "submissions"
        ][0]
        assert current["record_version"] != initial["record_version"]
        expect(
            upload(
                student,
                assignments[0],
                student_headers,
                valid,
                initial["record_version"],
            ),
            409,
        )
        expect(
            teacher.patch(
                f"/api/submissions/{first}/grade",
                headers=teacher_headers,
                json={
                    "score": 80,
                    "feedback": "Prueba",
                    "version": initial["record_version"],
                },
            ),
            409,
        )
        expect(
            teacher.patch(
                f"/api/submissions/{first}/grade",
                headers=teacher_headers,
                json={
                    "score": 80,
                    "feedback": "Prueba",
                    "version": current["record_version"],
                },
            ),
            200,
        )
        expect(upload(student, assignments[0], student_headers, valid), 409)
        with patch("app.BASE_QUOTA_BYTES", len(replacement) + len(valid) - 1):
            expect(upload(student, assignments[1], student_headers, valid), 409)
        with connection() as db:
            db.execute("DELETE FROM operation_limits")
        with patch("app.MAX_STUDENT_FILES", 1):
            expect(upload(student, assignments[1], student_headers, valid), 409)
        with connection() as db:
            db.execute("DELETE FROM operation_limits")
        with connection() as db:
            one(
                db,
                """DECLARE @result int;
                EXEC @result=sp_getapplock @Resource=?, @LockMode='Exclusive', @LockOwner='Transaction';
                SELECT @result AS result;""",
                f"SAVIA_SUBMISSION_{student_id}",
            )
            expect(
                student.post(
                    f"/api/assignments/{assignments[1]}/submit",
                    headers=student_headers,
                    data={"content": "X"},
                ),
                429,
            )
        with connection() as db:
            db.execute("DELETE FROM operation_limits")
        for _ in range(10):
            expect(
                student.post(
                    f"/api/assignments/{assignments[1]}/submit",
                    headers=student_headers,
                    data={"content": "Texto"},
                ),
                201,
            )
        expect(
            student.post(
                f"/api/assignments/{assignments[1]}/submit",
                headers=student_headers,
                data={"content": "Texto"},
            ),
            429,
        )
        with connection() as db:
            legacy = one(
                db,
                """INSERT INTO submissions(assignment_id,student_id,content,file_name,file_size,file_data)
                OUTPUT INSERTED.id VALUES (?,?, 'Adjunto anterior','anterior.pdf',?,?)""",
                assignments[2],
                other_id,
                len(valid),
                pyodbc.Binary(valid),
            )["id"]
        expect(other.get(f"/api/submissions/{legacy}/file"), 200)
        with connection() as db:
            assert (
                one(db, "SELECT file_scan_status FROM submissions WHERE id=?", legacy)[
                    "file_scan_status"
                ]
                == "CLEAN"
            )
            altered = bytearray(valid)
            altered[20] ^= 1
            db.execute(
                "UPDATE submissions SET file_data=? WHERE id=?",
                pyodbc.Binary(bytes(altered)),
                legacy,
            )
        expect(other.get(f"/api/submissions/{legacy}/file"), 422)
        with connection() as db:
            assert (
                one(db, "SELECT file_scan_status FROM submissions WHERE id=?", legacy)[
                    "file_scan_status"
                ]
                == "BLOCKED"
            )
        print(
            "OK: PDF real, firma, cifrado, activo, antimalware, MIME, tamaño, cuota, frecuencia, concurrencia, revisión anterior, integridad, descarga privada, JSON, enlaces, CSP y migraciones."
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
