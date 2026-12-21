"""Ensayo de respaldo y restauración: crea y elimina únicamente bases ficticias."""

import os
import re
import secrets
import time
from pathlib import Path

import pyodbc


def literal(value):
    return "N'" + str(value).replace("'", "''") + "'"


def main():
    settings = os.environ.get("SAVIA_TEST_SQL_CONNECTION", "").rstrip(";")
    if not settings or re.search(
        r"(?:^|;)\s*(Database|Initial Catalog)\s*=", settings, re.I
    ):
        raise RuntimeError("Configura SAVIA_TEST_SQL_CONNECTION sin seleccionar base.")
    suffix = secrets.token_hex(5)
    source = "SaviaRestoreTest_" + suffix
    restored = "SaviaRestoreCopy_" + suffix
    conn = pyodbc.connect(settings + ";Database=master", autocommit=True)
    cursor = conn.cursor()
    folder, data_dir, log_dir = cursor.execute("""SELECT
        CONVERT(nvarchar(512),SERVERPROPERTY('InstanceDefaultBackupPath')),
        CONVERT(nvarchar(512),SERVERPROPERTY('InstanceDefaultDataPath')),
        CONVERT(nvarchar(512),SERVERPROPERTY('InstanceDefaultLogPath'))""").fetchone()
    backup = Path(folder) / (source + ".bak")
    if backup.exists():
        raise RuntimeError("El archivo de ensayo ya existe.")
    created = set()
    began = time.monotonic()
    try:
        cursor.execute(f"CREATE DATABASE [{source}]")
        created.add(source)
        cursor.execute(f"USE [{source}]")
        cursor.execute(
            "CREATE TABLE recovery_probe (marker varchar(40) NOT NULL PRIMARY KEY, content nvarchar(100) NOT NULL)"
        )
        marker = secrets.token_hex(16)
        cursor.execute(
            "INSERT INTO recovery_probe VALUES (?,?)",
            marker,
            "Registro ficticio de restauración",
        )
        cursor.execute("USE master")
        cursor.execute(
            f"BACKUP DATABASE [{source}] TO DISK={literal(backup)} WITH COPY_ONLY,CHECKSUM,INIT"
        )
        while cursor.nextset():
            pass
        cursor.execute(f"RESTORE VERIFYONLY FROM DISK={literal(backup)} WITH CHECKSUM")
        while cursor.nextset():
            pass
        cursor.execute(f"RESTORE FILELISTONLY FROM DISK={literal(backup)}")
        files = {column[0]: index for index, column in enumerate(cursor.description)}
        moves = []
        for i, row in enumerate(cursor.fetchall()):
            logical = row[files["LogicalName"]]
            is_log = row[files["Type"]] == "L"
            target = Path(log_dir if is_log else data_dir) / (
                restored + "_" + str(i) + (".ldf" if is_log else ".mdf")
            )
            moves.append(f"MOVE {literal(logical)} TO {literal(target)}")
        created.add(restored)
        cursor.execute(
            f"RESTORE DATABASE [{restored}] FROM DISK={literal(backup)} WITH CHECKSUM,RECOVERY,"
            + ",".join(moves)
        )
        while cursor.nextset():
            pass
        result = cursor.execute(
            f"SELECT marker,content FROM [{restored}].dbo.recovery_probe"
        ).fetchone()
        assert result[0] == marker and result[1] == "Registro ficticio de restauración"
        cursor.execute(f"DBCC CHECKDB ([{restored}]) WITH NO_INFOMSGS")
        rows = cursor.fetchall() if cursor.description else []
        assert not rows
        print(
            "OK: respaldo CHECKSUM, VERIFYONLY, restauración, integridad y lectura ficticia en",
            round(time.monotonic() - began, 1),
            "segundos.",
        )
    finally:
        cursor.execute("USE master")
        for database in (restored, source):
            if (
                database in created
                and cursor.execute("SELECT DB_ID(?)", database).fetchone()[0]
                is not None
            ):
                cursor.execute(
                    f"ALTER DATABASE [{database}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
                )
                cursor.execute(f"DROP DATABASE [{database}]")
        if backup.name == source + ".bak" and backup.parent == Path(folder):
            try:
                backup.unlink(missing_ok=True)
            except OSError:
                try:
                    cursor.execute(f"RESTORE HEADERONLY FROM DISK={literal(backup)}")
                    columns = [column[0] for column in cursor.description]
                    row = cursor.fetchone()
                    if row and row[columns.index("DatabaseName")] == source:
                        cursor.execute("EXEC master.sys.xp_delete_files ?", str(backup))
                    else:
                        print("Archivo ficticio pendiente de limpieza:", backup)
                except pyodbc.Error:
                    print("Archivo ficticio pendiente de limpieza:", backup)
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
