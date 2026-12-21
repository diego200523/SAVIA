"""Pruebas integradas de preferencias y servicios académicos en una base desechable."""

import os
import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyodbc
from cryptography.fernet import Fernet

import app as mod
from database import connection, one
from migrate import migrate
from verify_phase4 import assert_status, login_privileged


def login(client, address):
    result = assert_status(
        client.post(
            "/api/auth/login", json={"email": address, "password": "FixturePass!2026"}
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
    name = "SaviaPhase67Test_" + secrets.token_hex(5)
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
            ids = {}
            for prefix, role in (
                ("teacher", "DOCENTE"),
                ("otherteacher", "DOCENTE"),
                ("student", "ESTUDIANTE"),
                ("second", "ESTUDIANTE"),
                ("outsider", "ESTUDIANTE"),
                ("admin", "ADMINISTRATIVO"),
                ("super", "SUPERADMIN"),
            ):
                ids[prefix] = one(
                    db,
                    "INSERT INTO users(full_name,email,password_hash,role) OUTPUT INSERTED.id VALUES (?,?,?,?)",
                    prefix,
                    prefix + "@example.test",
                    mod.hash_password("FixturePass!2026"),
                    role,
                )["id"]
            course_id = one(
                db,
                """INSERT INTO courses(code,title,description,category,period,teacher_id)
                OUTPUT INSERTED.id VALUES ('TEST-1','Curso de prueba','Descripcion','General','2026',?)""",
                ids["teacher"],
            )["id"]
            module_id = one(
                db,
                "INSERT INTO modules(course_id,title) OUTPUT INSERTED.id VALUES (?,'Módulo inicial')",
                course_id,
            )["id"]
            db.execute(
                "INSERT INTO lessons(module_id,title,content_type,content_body) VALUES (?,'Lectura real','LECTURA','Contenido del curso')",
                module_id,
            )
            for member in ("student", "second"):
                db.execute(
                    "INSERT INTO enrollments(course_id,student_id) VALUES (?,?)",
                    course_id,
                    ids[member],
                )
        clients = {key: mod.app.test_client() for key in ids}
        headers = {
            key: (
                login_privileged(clients[key], key + "@example.test")
                if key in ("admin", "super")
                else login(clients[key], key + "@example.test")
            )
            for key in ids
        }

        def call(actor, method, path, expected=200, data=None):
            return assert_status(
                clients[actor].open(
                    "/api" + path, method=method, headers=headers[actor], json=data
                ),
                expected,
            )

        assert call("student", "GET", "/auth/preferences") == {
            "activity_reminders": True,
            "recent_notices": True,
            "academic_reminders": True,
        }
        prefs = {
            "activity_reminders": False,
            "recent_notices": True,
            "academic_reminders": True,
        }
        call("student", "PATCH", "/auth/preferences", 200, prefs)
        assert call("student", "GET", "/dashboard")["preferences"] == prefs
        assert call("second", "GET", "/auth/preferences")["activity_reminders"] is True
        call(
            "student",
            "PATCH",
            "/auth/preferences",
            400,
            {"activity_reminders": "no", "recent_notices": True},
        )
        ticket = call(
            "student",
            "POST",
            "/support",
            201,
            {
                "category": "TECNICO",
                "title": "Prueba de soporte",
                "body": "Problema ficticio",
            },
        )["id"]
        assert len(call("student", "GET", "/support")["tickets"]) == 1
        assert call("second", "GET", "/support")["tickets"] == []
        call("outsider", "GET", f"/support/{ticket}", 404)
        call(
            "second", "POST", f"/support/{ticket}/reply", 404, {"body": "No autorizado"}
        )
        call("student", "PATCH", f"/support/{ticket}", 403, {"status": "RESUELTA"})
        call("admin", "PATCH", f"/support/{ticket}", 200, {"status": "EN_CURSO"})
        call(
            "admin",
            "POST",
            f"/support/{ticket}/reply",
            201,
            {"body": "Respuesta de prueba"},
        )
        assert len(call("student", "GET", f"/support/{ticket}")["messages"]) == 2
        call("admin", "PATCH", f"/support/{ticket}", 200, {"status": "RESUELTA"})
        call("student", "POST", f"/support/{ticket}/reply", 409, {"body": "Cerrado"})

        resource = {
            "courseId": course_id,
            "title": "Recurso de prueba",
            "topic": "Tema",
            "resourceType": "LECTURA",
            "body": "Primera versión",
        }
        rid = call("teacher", "POST", "/library", 201, resource)["id"]
        assert len(call("student", "GET", "/library")["lessons"]) == 1
        assert len(call("student", "GET", "/library")["resources"]) == 1
        assert call("outsider", "GET", "/library")["resources"] == []
        call("student", "POST", "/library", 403, resource)
        call(
            "otherteacher", "PATCH", f"/library/{rid}", 404, {**resource, "revision": 1}
        )
        call(
            "teacher",
            "PATCH",
            f"/library/{rid}",
            200,
            {**resource, "revision": 1, "body": "Segunda versión"},
        )
        call("teacher", "PATCH", f"/library/{rid}", 409, {**resource, "revision": 1})
        call("outsider", "GET", f"/library/{rid}/versions", 404)
        assert [
            v["revision"]
            for v in call("student", "GET", f"/library/{rid}/versions")["versions"]
        ] == [2, 1]
        call(
            "teacher",
            "POST",
            "/library",
            400,
            {**resource, "resourceType": "VIDEO", "body": "javascript:alert(1)"},
        )

        start = (datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1)).isoformat(
            timespec="seconds"
        )
        slot = {
            "courseId": course_id,
            "topic": "Tutoría de prueba",
            "startsAt": start,
            "duration": 30,
            "capacity": 1,
        }
        sid = call("teacher", "POST", "/tutoring", 201, slot)["id"]
        call("teacher", "POST", "/tutoring", 409, slot)
        call("outsider", "POST", f"/tutoring/{sid}/request", 404, {"reason": "Ajeno"})
        request = call(
            "student",
            "POST",
            f"/tutoring/{sid}/request",
            201,
            {"reason": "Duda privada"},
        )["id"]
        another = call(
            "second", "POST", f"/tutoring/{sid}/request", 201, {"reason": "Otro motivo"}
        )["id"]
        assert [
            item["id"]
            for item in call("student", "GET", "/tutoring")["slots"][0]["requests"]
        ] == [request]
        call(
            "student",
            "PATCH",
            f"/tutoring/{sid}/requests/{another}",
            404,
            {"status": "CANCELADA"},
        )
        call(
            "student",
            "PATCH",
            f"/tutoring/{sid}/requests/{request}",
            403,
            {"status": "ACEPTADA"},
        )
        call(
            "teacher",
            "PATCH",
            f"/tutoring/{sid}/requests/{request}",
            200,
            {"status": "ACEPTADA"},
        )
        call(
            "teacher",
            "PATCH",
            f"/tutoring/{sid}/requests/{another}",
            409,
            {"status": "ACEPTADA"},
        )
        call(
            "student",
            "PATCH",
            f"/tutoring/{sid}/requests/{request}",
            200,
            {"status": "CANCELADA"},
        )
        call(
            "teacher",
            "PATCH",
            f"/tutoring/{sid}/requests/{another}",
            200,
            {"status": "ACEPTADA"},
        )
        call("teacher", "PATCH", f"/tutoring/{sid}", 200, {"status": "CANCELADA"})
        assert (
            call("second", "GET", "/tutoring")["slots"][0]["requests"][0]["status"]
            == "CANCELADA"
        )

        with connection() as db:
            finished_slot = one(
                db,
                """INSERT INTO tutoring_slots(course_id,teacher_id,topic,starts_at,duration_minutes,capacity)
                OUTPUT INSERTED.id VALUES (?,?,'Tutoría anterior',DATEADD(day,-1,SYSUTCDATETIME()),30,2)""",
                course_id,
                ids["teacher"],
            )["id"]
            finished_request = one(
                db,
                """INSERT INTO tutoring_requests(slot_id,student_id,reason,status)
                OUTPUT INSERTED.id VALUES (?,?,'Seguimiento ficticio','ACEPTADA')""",
                finished_slot,
                ids["student"],
            )["id"]
        call(
            "teacher",
            "PATCH",
            f"/tutoring/{finished_slot}/requests/{finished_request}",
            200,
            {"status": "ASISTIO"},
        )
        call(
            "teacher",
            "PATCH",
            f"/tutoring/{finished_slot}/requests/{finished_request}/followup",
            200,
            {"followup": "Revisar el ejercicio"},
        )
        call(
            "student",
            "PATCH",
            f"/tutoring/{finished_slot}/requests/{finished_request}/followup",
            403,
            {"followup": "No autorizado"},
        )
        student_slots = call("student", "GET", "/tutoring")["slots"]
        assert (
            next(slot for slot in student_slots if slot["id"] == finished_slot)[
                "requests"
            ][0]["followup"]
            == "Revisar el ejercicio"
        )
        second_slots = call("second", "GET", "/tutoring")["slots"]
        assert (
            next(slot for slot in second_slots if slot["id"] == finished_slot)[
                "requests"
            ]
            == []
        )

        thread = call(
            "student",
            "POST",
            "/forums",
            201,
            {"courseId": course_id, "title": "Foro de prueba", "body": "Primera duda"},
        )["id"]
        call("outsider", "GET", f"/forums/{thread}", 404)
        post = call(
            "second",
            "POST",
            f"/forums/{thread}/reply",
            201,
            {"body": "Respuesta de prueba"},
        )["id"]
        call(
            "student",
            "POST",
            f"/forums/{thread}/posts/{post}/report",
            201,
            {"reason": "Reporte de prueba"},
        )
        assert call("student", "GET", f"/forums/{thread}")["reports"] == []
        assert len(call("teacher", "GET", f"/forums/{thread}")["reports"]) == 1
        call(
            "student",
            "PATCH",
            f"/forums/{thread}/posts/{post}",
            403,
            {"decision": "OCULTAR"},
        )
        call(
            "teacher",
            "PATCH",
            f"/forums/{thread}/posts/{post}",
            200,
            {"decision": "OCULTAR"},
        )
        assert len(call("student", "GET", f"/forums/{thread}")["posts"]) == 1
        assert len(call("teacher", "GET", f"/forums/{thread}")["posts"]) == 2
        call("teacher", "PATCH", f"/forums/{thread}", 200, {"closed": True})
        call("second", "POST", f"/forums/{thread}/reply", 409, {"body": "Cerrado"})

        attendance = {
            "courseId": course_id,
            "studentId": ids["student"],
            "classDate": "2026-01-10",
            "status": "AUSENTE",
        }
        call("student", "POST", "/attendance", 403, attendance)
        call("teacher", "POST", "/attendance", 200, attendance)
        call(
            "teacher",
            "POST",
            "/attendance",
            200,
            {**attendance, "status": "JUSTIFICADA"},
        )
        call(
            "teacher",
            "POST",
            "/attendance",
            404,
            {**attendance, "studentId": ids["outsider"]},
        )
        assert (
            call("student", "GET", "/attendance")["records"][0]["status"]
            == "JUSTIFICADA"
        )
        assert call("second", "GET", "/attendance")["records"] == []
        assert call("outsider", "GET", "/attendance")["records"] == []
        for days in (1, 2):
            call(
                "teacher",
                "POST",
                "/attendance",
                200,
                {
                    **attendance,
                    "studentId": ids["second"],
                    "classDate": (
                        datetime.now(UTC).date() - timedelta(days=days)
                    ).isoformat(),
                },
            )
        alert = call("teacher", "GET", "/attendance")["followup"]
        assert alert[0]["student_name"] == "second" and alert[0]["absences"] == 2
        assert call("student", "GET", "/attendance")["followup"] == []
        quiz = call(
            "teacher",
            "POST",
            "/quizzes",
            201,
            {
                "courseId": course_id,
                "title": "Evaluación de prueba",
                "instructions": "Selecciona una opción",
                "closesAt": start,
                "questions": [
                    {
                        "prompt": "¿Cuánto es 2 + 2?",
                        "options": ["3", "4", "5", "6"],
                        "correctIndex": 1,
                    }
                ],
            },
        )["id"]
        call("outsider", "GET", f"/quizzes/{quiz}", 404)
        detail = call("student", "GET", f"/quizzes/{quiz}")
        question = detail["questions"][0]
        assert "correct_index" not in question
        call(
            "student",
            "POST",
            f"/quizzes/{quiz}/submit",
            400,
            {"answers": {str(question["id"]): 19}},
        )
        attempt = call(
            "student",
            "POST",
            f"/quizzes/{quiz}/submit",
            201,
            {"answers": {str(question["id"]): 1}},
        )
        assert attempt == {"correct_count": 1, "question_count": 1}
        call(
            "student",
            "POST",
            f"/quizzes/{quiz}/submit",
            409,
            {"answers": {str(question["id"]): 1}},
        )
        assert call("second", "GET", f"/quizzes/{quiz}")["attempts"] == []
        assert len(call("teacher", "GET", f"/quizzes/{quiz}")["attempts"]) == 1
        msg = call(
            "teacher",
            "POST",
            "/messages",
            201,
            {
                "courseId": course_id,
                "recipientId": ids["student"],
                "body": "Mensaje privado de prueba",
            },
        )["id"]
        call(
            "student",
            "POST",
            "/messages",
            404,
            {
                "courseId": course_id,
                "recipientId": ids["second"],
                "body": "No permitido",
            },
        )
        assert call("student", "GET", "/dashboard")["unread_messages"] == 1
        assert call("second", "GET", "/messages")["messages"] == []
        call("second", "PATCH", f"/messages/{msg}/read", 404)
        call("admin", "GET", "/messages", 403)
        report = call(
            "student",
            "POST",
            f"/messages/{msg}/report",
            201,
            {"reason": "Reporte ficticio"},
        )["id"]
        assert len(call("admin", "GET", "/messages/reports")["reports"]) == 1
        call("student", "GET", "/messages/reports", 403)
        call("admin", "PATCH", f"/messages/reports/{report}", 200)
        bank = call("teacher", "GET", f"/quizzes/bank/{course_id}")
        assert bank["questions"][0]["correct_index"] == 1
        call("student", "GET", f"/quizzes/bank/{course_id}", 403)
        assert any(
            event.get("kind") == "QUIZ"
            for event in call("student", "GET", "/calendar")["events"]
        )
        call(
            "student", "PATCH", "/auth/preferences", 200, {"academic_reminders": False}
        )
        assert (
            call("student", "GET", "/auth/preferences")["activity_reminders"] is False
        )
        call("student", "PATCH", "/auth/preferences", 200, {"academic_reminders": True})
        csv_data = "course_code,student_email\nTEST-1,outsider@example.test"
        call("student", "POST", "/admin/enrollments/preview", 403, {"csv": csv_data})
        preview = call(
            "admin", "POST", "/admin/enrollments/preview", 200, {"csv": csv_data}
        )
        assert preview["rows"][0]["existing"] is False
        call(
            "admin",
            "POST",
            "/admin/enrollments/import",
            409,
            {"csv": csv_data, "digest": "0" * 64},
        )
        result = call(
            "admin",
            "POST",
            "/admin/enrollments/import",
            200,
            {"csv": csv_data, "digest": preview["digest"]},
        )
        assert result == {"added": 1, "existing": 0}
        assert (
            call(
                "admin",
                "POST",
                "/admin/enrollments/import",
                200,
                {"csv": csv_data, "digest": preview["digest"]},
            )["added"]
            == 0
        )
        with connection() as db:
            assignment = one(
                db,
                """INSERT INTO assignments(course_id,title,instructions,due_date,created_by)
                OUTPUT INSERTED.id VALUES (?,'=PRUEBA','Ficticia',CONVERT(date,GETDATE()),?)""",
                course_id,
                ids["teacher"],
            )["id"]
            db.execute(
                "INSERT INTO submissions(assignment_id,student_id,content,score,graded_by) VALUES (?,?,'Ficticia',85,?)",
                assignment,
                ids["student"],
                ids["teacher"],
            )
        response = clients["teacher"].get("/api/grades/export")
        assert (
            response.status_code == 200
            and "attachment" in response.headers["Content-Disposition"]
        )
        assert b"curso,actividad,estudiante" in response.data
        assert b"'=PRUEBA" in response.data
        assert clients["student"].get("/api/grades/export").status_code == 403
        print(
            "OK: preferencias, soporte, biblioteca, tutorías, foros, asistencia, evaluaciones, importación y exportación."
        )

        for actor in ("admin", "super"):
            overview = call(actor, "GET", "/admin/academic")
            assert len(overview["courses"]) == 1
            assert overview["courses"][0]["enrollments"] == 3
            assert overview["courses"][0]["quizzes"] == 1
        call("student", "GET", "/admin/academic", 403)
        call(
            "teacher",
            "PATCH",
            f"/admin/courses/{course_id}",
            403,
            {"title": "No autorizado"},
        )
        call(
            "admin", "PATCH", f"/admin/courses/{course_id}", 200, {"status": "ARCHIVED"}
        )
        assert (
            call("student", "GET", f"/courses/{course_id}")["course"]["status"]
            == "ARCHIVED"
        )
        archived_detail = call("student", "GET", f"/courses/{course_id}")
        lesson_id = archived_detail["modules"][0]["lessons"][0]["id"]
        call("student", "POST", f"/lessons/{lesson_id}/complete", 409)
        assert not call("student", "GET", "/calendar")["events"]
        call("super", "PATCH", f"/admin/courses/{course_id}", 200, {"status": "ACTIVE"})
        new_course = call(
            "admin",
            "POST",
            "/courses",
            201,
            {
                "code": "TEST-ADMIN",
                "title": "Z prueba administrativa",
                "description": "Curso auxiliar ficticio",
                "category": "Pruebas",
                "period": "2026",
                "teacherId": ids["otherteacher"],
            },
        )["id"]
        new_slot = call(
            "otherteacher",
            "POST",
            "/tutoring",
            201,
            {
                "courseId": new_course,
                "topic": "Tutoría administrativa",
                "startsAt": start,
                "duration": 30,
                "capacity": 2,
            },
        )["id"]
        call(
            "admin",
            "PATCH",
            f"/admin/courses/{new_course}",
            409,
            {"status": "ARCHIVED"},
        )
        call("admin", "PATCH", f"/admin/tutoring/{new_slot}/cancel", 200, {})
        call(
            "super",
            "PATCH",
            f"/admin/courses/{new_course}",
            200,
            {"status": "ARCHIVED"},
        )
        call(
            "admin",
            "PATCH",
            f"/admin/courses/{new_course}",
            200,
            {
                "status": "ACTIVE",
                "teacherId": ids["teacher"],
                "title": "Z gestión revisada",
            },
        )
        call("otherteacher", "GET", f"/courses/{new_course}", 404)
        assert (
            call("teacher", "GET", f"/courses/{new_course}")["course"]["title"]
            == "Z gestión revisada"
        )
        call(
            "admin",
            "PATCH",
            f"/admin/users/{ids['outsider']}",
            200,
            {"fullName": "outsider actualizado", "department": "Prueba"},
        )
        directory = call("super", "GET", "/admin/users")["users"]
        assert (
            next(user for user in directory if user["id"] == ids["outsider"])[
                "full_name"
            ]
            == "outsider actualizado"
        )
        call(
            "admin",
            "PATCH",
            f"/admin/users/{ids['super']}",
            403,
            {"status": "SUSPENDED"},
        )
        print(
            "OK: administración de materias, archivo y reactivación, cambio de docente, cancelación de tutorías y edición de cuentas."
        )
        if os.environ.get("SAVIA_PLAYWRIGHT_MODULE"):
            run_browser(clients)
    finally:
        if created:
            master.execute(
                f"ALTER DATABASE [{name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
            )
            master.execute(f"DROP DATABASE [{name}]")
        master.close()


def run_browser(clients):
    import subprocess
    import threading
    from werkzeug.serving import make_server

    for actor in ("teacher", "admin", "super"):
        os.environ["SAVIA_FIXTURE_" + actor.upper()] = (
            clients[actor].get_cookie("savia_sid").value
        )
    server = make_server("127.0.0.1", 4011, mod.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        subprocess.run(
            ["node", str(Path(__file__).with_name("verify_browser.cjs"))], check=True
        )
    finally:
        server.shutdown()
        thread.join()


if __name__ == "__main__":
    main()
