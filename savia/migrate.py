"""Aplica migraciones aditivas e idempotentes de SAVIA a una base existente."""

from pathlib import Path
import hashlib

from database import connection, one


def migrate(db):
    if not one(db, "SELECT OBJECT_ID('dbo.users', 'U') AS users")["users"]:
        raise RuntimeError("La base no contiene el esquema inicial de SAVIA.")
    lock = one(
        db,
        """DECLARE @result int;
        EXEC @result = sp_getapplock @Resource='SAVIA_SCHEMA', @LockMode='Exclusive',
            @LockOwner='Transaction', @LockTimeout=10000;
        SELECT @result AS result;""",
    )
    if lock["result"] < 0:
        raise RuntimeError("No se pudo bloquear el esquema para migrarlo.")
    db.execute("""IF OBJECT_ID('dbo.schema_migrations','U') IS NULL
        CREATE TABLE dbo.schema_migrations (
            version varchar(128) PRIMARY KEY, sha256 char(64) NOT NULL,
            applied_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME())""")
    for migration in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
        source = migration.read_text(encoding="utf-8")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        recorded = one(
            db, "SELECT sha256 FROM schema_migrations WHERE version=?", migration.name
        )
        if recorded:
            if recorded["sha256"] != digest:
                raise RuntimeError(
                    f"La migración ya aplicada fue modificada: {migration.name}"
                )
            continue
        db.execute(source)
        db.execute(
            "INSERT INTO schema_migrations(version,sha256) VALUES (?,?)",
            migration.name,
            digest,
        )


if __name__ == "__main__":
    with connection() as db:
        name = one(db, "SELECT DB_NAME() AS name")["name"]
        migrate(db)
    print(f"Migraciones verificadas en {name}.")
