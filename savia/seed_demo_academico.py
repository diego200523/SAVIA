"""Carga un conjunto académico reproducible de personas y contenido ficticio."""

import argparse
import json
import secrets
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from app import hash_password
from database import connection, one, rows

BATCH = "demo-academico-2026-12-v1"
DOMAIN = "savia.example"
STUDENTS = [
    "Andrea Molina",
    "Gabriel Reyes",
    "Camila Ledesma",
    "Nicolás Cevallos",
    "Isabella Ríos",
    "Mateo Espinosa",
    "Daniela Muñoz",
    "Samuel Herrera",
    "Lucía Viteri",
    "Sebastián Ponce",
    "Paula Navarro",
    "Joaquín Vega",
    "Valentina Ortega",
    "David Guano",
    "Emilia Cordero",
    "Adrián Montalvo",
    "Renata Silva",
    "Javier Mora",
    "Sofía Arias",
    "Diego Zambrano",
    "Mía Cabrera",
    "Tomás Rivadeneira",
    "Elena Fuentes",
    "Lucas Hidalgo",
]
TABLES = (
    "users",
    "courses",
    "enrollments",
    "modules",
    "lessons",
    "assignments",
    "submissions",
    "announcements",
    "lesson_progress",
    "library_resources",
    "library_versions",
    "quizzes",
    "quiz_questions",
    "quiz_attempts",
    "quiz_answers",
    "tutoring_slots",
    "tutoring_requests",
    "forum_threads",
    "forum_posts",
    "attendance_records",
    "course_messages",
    "support_tickets",
    "support_messages",
)


def validate_courses():
    content = json.loads(
        Path(__file__).with_name("demo_academico.json").read_text(encoding="utf-8")
    )
    assert len(content) == len({item["code"] for item in content})
    for item in content:
        assert len(item["modules"]) >= 2 and len(item["assignments"]) >= 3
        assert 1 <= len(item["quiz"]) <= 20
        for _, _, lessons in item["modules"]:
            assert len(lessons) >= 2
            for _, text in lessons:
                assert len(text) > 200
        for _, options, correct in item["quiz"]:
            assert len(options) == len(set(options)) and 2 <= len(options) <= 5
            assert 0 <= correct < len(options)
    return content


def insert_id(db, table, **values):
    columns = ",".join(values)
    marks = ",".join("?" for _ in values)
    return one(
        db,
        f"INSERT INTO dbo.{table}({columns}) OUTPUT INSERTED.id VALUES ({marks})",
        *values.values(),
    )["id"]


def insert(db, table, **values):
    columns = ",".join(values)
    marks = ",".join("?" for _ in values)
    db.execute(f"INSERT INTO dbo.{table}({columns}) VALUES ({marks})", *values.values())


def new_user(db, name, email, role):
    if one(db, "SELECT id FROM dbo.users WHERE email=?", email):
        raise RuntimeError(
            f"La cuenta de prueba {email} ya existe fuera de esta carga."
        )
    password = "Savia!" + secrets.token_urlsafe(14)
    user_id = insert_id(
        db,
        "users",
        full_name=name,
        email=email,
        password_hash=hash_password(password),
        role=role,
        department="Ingeniería y Tecnología · Demostración",
    )
    return user_id, password


def counts(db):
    return {
        table: one(db, f"SELECT COUNT(*) AS total FROM dbo.{table}")["total"]
        for table in TABLES
    }


def seed(db, courses):
    lock = one(
        db,
        """DECLARE @result int;
        EXEC @result=sp_getapplock @Resource='SAVIA_DEMO_CONTENT',@LockMode='Exclusive',
        @LockOwner='Transaction',@LockTimeout=10000;
        SELECT @result AS result;""",
    )
    if lock["result"] < 0:
        raise RuntimeError("No fue posible bloquear la carga de demostración.")
    if one(
        db,
        "SELECT id FROM dbo.audit_logs WHERE action='DEMO_CONTENT_SEEDED' AND target_id=?",
        BATCH,
    ):
        return {}, {}
    before = counts(db)
    teachers = {}
    students = []
    accounts = {}
    for item in courses:
        if item.get("existing"):
            existing = one(
                db,
                """SELECT c.id,c.teacher_id,u.role,u.status FROM dbo.courses c
                JOIN dbo.users u ON u.id=c.teacher_id WHERE c.code=? AND c.status='ACTIVE'""",
                item["code"],
            )
            if (
                not existing
                or existing["role"] != "DOCENTE"
                or existing["status"] != "ACTIVE"
            ):
                raise RuntimeError(
                    f"No está disponible la materia existente {item['code']}."
                )
        elif item["teacherEmail"] not in teachers:
            email = "docente." + item["teacherEmail"] + "@" + DOMAIN
            teacher_id, password = new_user(db, item["teacher"], email, "DOCENTE")
            teachers[item["teacherEmail"]] = teacher_id
            if not accounts.get("docente"):
                accounts["docente"] = {
                    "email": email,
                    "password": password,
                    "name": item["teacher"],
                }

    for index, name in enumerate(STUDENTS, 1):
        email = f"estudiante.demo.{index:02d}@{DOMAIN}"
        student_id, password = new_user(db, name, email, "ESTUDIANTE")
        students.append(student_id)
        if index == 1:
            accounts["estudiante"] = {
                "email": email,
                "password": password,
                "name": name,
            }

    practice = one(
        db,
        """SELECT id FROM dbo.users WHERE email='estudiante.prueba@savia.example'
        AND role='ESTUDIANTE' AND status='ACTIVE'""",
    )
    practice_courses = {"PROG-101", "BD-220", "MAT-201", "UX-215", "CS-305", "DAT-330"}
    today = date.today()
    now = datetime.now(UTC).replace(tzinfo=None)

    for index, item in enumerate(courses):
        if item.get("existing"):
            entry = one(
                db, "SELECT id,teacher_id FROM dbo.courses WHERE code=?", item["code"]
            )
            course_id, teacher_id = entry["id"], entry["teacher_id"]
        else:
            teacher_id = teachers[item["teacherEmail"]]
            if one(db, "SELECT id FROM dbo.courses WHERE code=?", item["code"]):
                raise RuntimeError(f"Ya existe un curso con código {item['code']}.")
            course_id = insert_id(
                db,
                "courses",
                code=item["code"],
                title=item["title"],
                description=item["description"],
                category=item["category"],
                period="2026-2 · Demo",
                teacher_id=teacher_id,
            )
        enrolled = [
            students[(index * 7 + offset) % len(students)] for offset in range(8)
        ]
        # La cuenta de prueba que ya utiliza el propietario conserva sus datos;
        # se le agregan materias para que pueda explorar la interfaz móvil.
        members = enrolled + (
            [practice["id"]] if practice and item["code"] in practice_courses else []
        )
        for student_id in members:
            if not one(
                db,
                "SELECT id FROM dbo.enrollments WHERE course_id=? AND student_id=?",
                course_id,
                student_id,
            ):
                insert_id(db, "enrollments", course_id=course_id, student_id=student_id)

        position = one(
            db,
            "SELECT ISNULL(MAX(position),0) AS position FROM dbo.modules WHERE course_id=?",
            course_id,
        )["position"]
        lesson_ids = []
        for unit_index, (title, summary, lessons) in enumerate(item["modules"], 1):
            module = insert_id(
                db,
                "modules",
                course_id=course_id,
                title=title,
                summary=summary,
                position=position + unit_index,
            )
            for lesson_index, (lesson_title, content) in enumerate(lessons, 1):
                lesson_id = insert_id(
                    db,
                    "lessons",
                    module_id=module,
                    title=lesson_title,
                    content_type="LECTURA",
                    content_body=content,
                    duration_minutes=20,
                    position=lesson_index,
                )
                lesson_ids.append(lesson_id)
        for member_index, student_id in enumerate(enrolled):
            for lesson_id in lesson_ids[: 1 + member_index % 3]:
                insert_id(
                    db,
                    "lesson_progress",
                    user_id=student_id,
                    lesson_id=lesson_id,
                    completed_at=now - timedelta(days=1 + member_index % 4),
                )

        activity_ids = []
        for activity_index, (title, instructions, maximum) in enumerate(
            item["assignments"]
        ):
            due = today + timedelta(
                days=(-3, 6 + index % 3, 17 + index % 4)[activity_index]
            )
            activity = insert_id(
                db,
                "assignments",
                course_id=course_id,
                title=title,
                instructions=instructions,
                due_date=due,
                max_score=maximum,
                created_by=teacher_id,
                created_at=now - timedelta(days=8),
            )
            activity_ids.append(activity)
            for member_index, student_id in enumerate(
                enrolled[:3]
                if activity_index == 0
                else enrolled[:2]
                if activity_index == 1
                else []
            ):
                sample = (
                    f"Entrega académica de ejemplo — {title}.\n"
                    f"Asignatura: {item['title']}.\n"
                    f"Objetivo trabajado: {item['modules'][0][1]}\n"
                    f"Desarrollo: estudié los apartados de {item['modules'][0][2][0][0].lower()} "
                    f"y {item['modules'][0][2][1][0].lower()}; preparé un ejemplo, revisé el resultado esperado "
                    "y dejé anotadas las comprobaciones que debo repetir.\n"
                    "Conclusión: la práctica permitió reconocer los conceptos y documentar el procedimiento."
                )
                graded = activity_index == 0
                points = (
                    (78 + ((index * 7 + member_index * 5) % 20)) * maximum / 100
                    if graded
                    else None
                )
                insert_id(
                    db,
                    "submissions",
                    assignment_id=activity,
                    student_id=student_id,
                    content=sample,
                    score=points,
                    feedback=(
                        "Buen desarrollo. Mejora la justificación de los resultados con un ejemplo adicional."
                        if graded
                        else None
                    ),
                    graded_by=teacher_id if graded else None,
                    submitted_at=now - timedelta(days=4 if graded else 1),
                    graded_at=now - timedelta(days=2) if graded else None,
                )

        guide = (
            f"Guía de trabajo de {item['title']}\n\nObjetivos\n"
            + "\n".join(f"• {module[1]}" for module in item["modules"])
            + "\n\nOrganización de estudio\n"
            + "\n".join(
                f"• {module[0]}: " + ", ".join(lesson[0] for lesson in module[2])
                for module in item["modules"]
            )
            + "\n\nActividades\n"
            + "\n".join(
                f"• {assignment[0]}: {assignment[1]}"
                for assignment in item["assignments"]
            )
            + "\n\nRevisión\nConsulta las lecturas y realiza la evaluación de conocimientos. "
            + "Si tienes dudas, utiliza el foro o solicita una tutoría."
        )
        resource = insert_id(
            db,
            "library_resources",
            course_id=course_id,
            author_id=teacher_id,
            title="Guía de estudio: " + item["title"],
            topic="Plan de aprendizaje",
            resource_type="LECTURA",
            body=guide,
        )
        insert(
            db,
            "library_versions",
            resource_id=resource,
            revision=1,
            title="Guía de estudio: " + item["title"],
            topic="Plan de aprendizaje",
            resource_type="LECTURA",
            body=guide,
            author_id=teacher_id,
        )
        insert_id(
            db,
            "announcements",
            course_id=course_id,
            author_id=teacher_id,
            title="Bienvenida y plan de trabajo",
            body=f"Bienvenidos a {item['title']}. Consulta el plan de estudio de la biblioteca, las unidades y los próximos plazos. Este contenido forma parte de la demostración académica de SAVIA.",
            priority="NORMAL",
        )
        insert_id(
            db,
            "announcements",
            course_id=course_id,
            author_id=teacher_id,
            title="Recordatorio: " + item["assignments"][1][0],
            body=f"La fecha límite es {(today + timedelta(days=6 + index % 3)).isoformat()}. Revisa los criterios de la actividad y entrega tu solución antes del cierre.",
            priority="IMPORTANTE",
        )

        quiz_id = insert_id(
            db,
            "quizzes",
            course_id=course_id,
            created_by=teacher_id,
            title="Cuestionario: fundamentos de " + item["title"],
            instructions="Selecciona una respuesta por pregunta. Tienes un intento y puedes consultar las lecturas para prepararte.",
            closes_at=now + timedelta(days=10 + index % 3),
        )
        question_ids = []
        for question_index, (prompt, options, correct) in enumerate(item["quiz"], 1):
            question_ids.append(
                insert_id(
                    db,
                    "quiz_questions",
                    quiz_id=quiz_id,
                    position=question_index,
                    prompt=prompt,
                    options_json=json.dumps(options, ensure_ascii=False),
                    correct_index=correct,
                )
            )
        for member_index, student_id in enumerate(enrolled[:2]):
            answers = [
                (
                    (q[2] + 1) % len(q[1])
                    if (position + member_index + index) % 4 == 0
                    else q[2]
                )
                for position, q in enumerate(item["quiz"])
            ]
            attempt = insert_id(
                db,
                "quiz_attempts",
                quiz_id=quiz_id,
                student_id=student_id,
                correct_count=sum(
                    answer == question[2]
                    for answer, question in zip(answers, item["quiz"])
                ),
                question_count=len(question_ids),
                submitted_at=now - timedelta(hours=member_index + 2),
            )
            for question_id, answer in zip(question_ids, answers):
                insert(
                    db,
                    "quiz_answers",
                    attempt_id=attempt,
                    question_id=question_id,
                    selected_index=answer,
                )

        start = (now + timedelta(days=3 + index)).replace(
            hour=15, minute=0, second=0, microsecond=0
        )
        slot = insert_id(
            db,
            "tutoring_slots",
            course_id=course_id,
            teacher_id=teacher_id,
            topic="Tutoría de " + item["modules"][0][0].split(":")[-1].strip(),
            starts_at=start,
            duration_minutes=45,
            capacity=8,
        )
        insert_id(
            db,
            "tutoring_requests",
            slot_id=slot,
            student_id=enrolled[0],
            reason="Repasar los ejercicios de la primera unidad.",
            status="ACEPTADA",
        )
        insert_id(
            db,
            "tutoring_requests",
            slot_id=slot,
            student_id=enrolled[1],
            reason="Resolver una duda de la próxima actividad.",
            status="PENDIENTE",
        )

        thread = insert_id(
            db,
            "forum_threads",
            course_id=course_id,
            author_id=teacher_id,
            title="Preguntas y experiencias de la primera unidad",
        )
        insert_id(
            db,
            "forum_posts",
            thread_id=thread,
            author_id=teacher_id,
            body=f"En este foro compartiremos dudas sobre {item['modules'][0][2][0][0].lower()}. Explica un ejemplo de aplicación y comenta respetuosamente las ideas del grupo.",
        )
        insert_id(
            db,
            "forum_posts",
            thread_id=thread,
            author_id=enrolled[0],
            body=f"Estudié el ejemplo de {item['modules'][0][2][0][0].lower()}. Me gustaría revisar un ejercicio adicional durante la tutoría.",
        )
        insert_id(
            db,
            "forum_posts",
            thread_id=thread,
            author_id=teacher_id,
            body="Gracias por participar. Lleva tu ejercicio y los pasos que ya intentaste; lo revisaremos en la próxima tutoría.",
        )

        for day_index in range(3):
            for member_index, student_id in enumerate(enrolled):
                status = (
                    "AUSENTE"
                    if (day_index + member_index + index) % 9 == 0
                    else "JUSTIFICADA"
                    if (day_index + member_index) % 11 == 0
                    else "PRESENTE"
                )
                insert(
                    db,
                    "attendance_records",
                    course_id=course_id,
                    student_id=student_id,
                    class_date=today - timedelta(days=2 + day_index * 2),
                    status=status,
                    marked_by=teacher_id,
                )
        insert_id(
            db,
            "course_messages",
            course_id=course_id,
            sender_id=teacher_id,
            recipient_id=enrolled[0],
            body=f"Hola. Ya está disponible el material de {item['title']}. Puedes consultar las unidades y el calendario para organizar tu estudio.",
            created_at=now - timedelta(hours=6),
        )
        if practice and practice["id"] in members:
            insert_id(
                db,
                "course_messages",
                course_id=course_id,
                sender_id=teacher_id,
                recipient_id=practice["id"],
                body=f"Bienvenido a {item['title']}. Revisa la guía de estudio y las actividades de esta asignatura. Desde el teléfono también puedes consultar tutorías y mensajes.",
            )

    ticket = insert_id(
        db,
        "support_tickets",
        requester_id=students[1],
        category="CURSOS",
        title="Ejemplo: consulta sobre material de estudio",
        status="ABIERTA",
    )
    insert_id(
        db,
        "support_messages",
        ticket_id=ticket,
        author_id=students[1],
        body="Solicitud de demostración: ¿dónde se encuentran los materiales y las próximas fechas de entrega?",
    )
    ticket2 = insert_id(
        db,
        "support_tickets",
        requester_id=students[2],
        category="TECNICO",
        title="Ejemplo: consulta de acceso móvil",
        status="ABIERTA",
    )
    insert_id(
        db,
        "support_messages",
        ticket_id=ticket2,
        author_id=students[2],
        body="Solicitud de demostración: quiero consultar cómo acceder desde una pantalla pequeña.",
    )

    after = counts(db)
    added = {table: after[table] - before[table] for table in TABLES}
    if (
        added["users"] != len(students) + len(teachers)
        or added["courses"] != sum(not item.get("existing") for item in courses)
        or added["modules"] != sum(len(item["modules"]) for item in courses)
        or added["lessons"]
        != sum(len(module[2]) for item in courses for module in item["modules"])
        or added["assignments"] != sum(len(item["assignments"]) for item in courses)
        or added["quizzes"] != len(courses)
    ):
        raise RuntimeError("La carga no coincide con el inventario esperado.")
    insert_id(
        db,
        "audit_logs",
        actor_email="savia-demo@savia.example",
        actor_role="SYSTEM",
        action="DEMO_CONTENT_SEEDED",
        target_type="DATASET",
        target_id=BATCH,
        ip_address="127.0.0.1",
        details_json=json.dumps(added),
    )
    return added, accounts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="SaviaLmsPython")
    parser.add_argument(
        "--apply", action="store_true", help="Aplicar la carga en la base indicada."
    )
    args = parser.parse_args()
    courses = validate_courses()
    with connection() as db:
        actual = one(db, "SELECT DB_NAME() AS name")["name"]
        if actual != args.database:
            raise RuntimeError(
                f"La conexión apunta a {actual}, se esperaba {args.database}."
            )
        if not args.apply:
            print(
                f"Vista previa: {len(courses)} materias, {sum(not item.get('existing') for item in courses)} nuevas."
            )
            print("Materias:", ", ".join(item["title"] for item in courses))
            return
        added, accounts = seed(db, courses)
    if not added:
        print("La carga ya existe. No se duplicaron registros.")
        return
    print("Carga confirmada:", json.dumps(added, ensure_ascii=False))
    for role, account in accounts.items():
        print(
            f"Cuenta de prueba {role}: {account['name']} | {account['email']} | {account['password']}"
        )


if __name__ == "__main__":
    main()
