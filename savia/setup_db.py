"""Inicializa un esquema vacío e importa un respaldo original de SAVIA."""

import argparse
import getpass
import shutil
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pyodbc

from app import hash_password
from database import connection, one
from migrate import migrate

TABLES = (
    "users",
    "courses",
    "enrollments",
    "modules",
    "lessons",
    "assignments",
    "submissions",
    "announcements",
    "audit_logs",
    "lesson_progress",
)
DATES = {"due_date"}
TIMESTAMPS = {
    "created_at",
    "updated_at",
    "enrolled_at",
    "submitted_at",
    "graded_at",
    "completed_at",
    "locked_until",
}


def convert(key, value):
    if value is None:
        return None
    if key in DATES:
        return date.fromisoformat(value)
    if key in TIMESTAMPS:
        time = datetime.fromisoformat(value)
        return (
            time.astimezone(timezone.utc).replace(tzinfo=None) if time.tzinfo else time
        )
    return value


def import_data(db, archive, root, source):
    counts = {}
    for table in TABLES:
        columns = [row[1] for row in source.execute(f"PRAGMA table_info({table})")]
        actual = {
            row.column_name for row in db.cursor().columns(table=table, schema="dbo")
        }
        if not columns or any(column not in actual for column in columns):
            raise ValueError(f"El respaldo tiene un esquema inesperado en {table}.")
        records = source.execute(f"SELECT * FROM {table} ORDER BY id")
        dest_columns = columns + (["file_data"] if table == "submissions" else [])
        names = ", ".join(f"[{column}]" for column in dest_columns)
        parameters = ", ".join("?" for _ in dest_columns)
        db.execute(f"SET IDENTITY_INSERT dbo.[{table}] ON")
        count = 0
        for record in records:
            values = [convert(key, record[key]) for key in columns]
            if table == "submissions":
                key = (
                    record["file_storage_key"]
                    if "file_storage_key" in columns
                    else None
                )
                payload = None
                if key:
                    if (
                        PurePosixPath(key).name != key
                        or "\\" in key
                        or key in (".", "..")
                    ):
                        raise ValueError(
                            "El respaldo contiene un nombre de archivo inválido."
                        )
                    item = archive.getinfo(root + "uploads/" + key)
                    if item.file_size > 5 * 1024 * 1024:
                        raise ValueError("Un PDF del respaldo supera los 5 MB.")
                    payload = pyodbc.Binary(archive.read(item))
                values.append(payload)
            db.execute(
                f"INSERT INTO dbo.[{table}] ({names}) VALUES ({parameters})", *values
            )
            count += 1
        db.execute(f"SET IDENTITY_INSERT dbo.[{table}] OFF")
        counts[table] = count
    return counts


def from_zip(db, path):
    with ZipFile(path) as archive, TemporaryDirectory(prefix="savia-import-") as temp:
        matches = [
            entry for entry in archive.namelist() if entry.endswith("data/savia.db")
        ]
        if len(matches) != 1:
            raise ValueError("El ZIP debe contener una sola base data/savia.db.")
        entry = matches[0]
        root = entry.removesuffix("savia.db")
        destination = Path(temp) / "savia.db"
        for suffix in ("", "-wal"):
            if entry + suffix in archive.namelist():
                with (
                    archive.open(entry + suffix) as source,
                    (Path(str(destination) + suffix)).open("wb") as target,
                ):
                    shutil.copyfileobj(source, target)
        with closing(sqlite3.connect(destination)) as source:
            source.row_factory = sqlite3.Row
            if source.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError(
                    "La base de origen no pasó la comprobación de integridad."
                )
            return import_data(db, archive, root, source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--zip", type=Path, help="Importa datos originales excepto las sesiones."
    )
    mode.add_argument(
        "--admin", help="Crea una base nueva con este correo de superadministrador."
    )
    args = parser.parse_args()
    if args.admin:
        password = getpass.getpass("Contraseña de la primera cuenta: ")
        if (
            not 12 <= len(password) <= 128
            or "@" not in args.admin
            or len(args.admin) > 160
        ):
            parser.error(
                "Usa un correo válido y una contraseña de entre 12 y 128 caracteres."
            )
        if password != getpass.getpass("Confirma la contraseña: "):
            parser.error("Las contraseñas no coinciden.")
    with connection() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        name = one(db, "SELECT DB_NAME() AS db")["db"]
        if name.lower() in ("master", "msdb", "model", "tempdb") or one(
            db, "SELECT TOP 1 name FROM sys.tables"
        ):
            parser.error(
                "Configura una base de datos de destino vacía y dedicada a SAVIA."
            )
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        migrate(db)
        if args.zip:
            counts = from_zip(db, args.zip)
        else:
            db.execute(
                """INSERT INTO users (full_name,email,password_hash,role)
                VALUES (?,?,?,'SUPERADMIN')""",
                "Administración SAVIA",
                args.admin.strip().lower(),
                hash_password(password),
            )
            counts = {"users": 1}
    print(
        f"Base {name} inicializada: "
        + ", ".join(f"{key}={value}" for key, value in counts.items())
    )


if __name__ == "__main__":
    main()
