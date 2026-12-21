"""Limpieza operativa de datos temporales, conservando la bitácora académica."""

from database import connection


def maintain(db):
    counts = {}
    for table, statement in (
        (
            "api_metrics",
            "DELETE FROM api_metrics WHERE bucket<DATEADD(day,-30,SYSUTCDATETIME())",
        ),
        (
            "operation_limits",
            "DELETE FROM operation_limits WHERE expires_at<SYSUTCDATETIME()",
        ),
        ("login_limits", "DELETE FROM login_limits WHERE expires_at<SYSUTCDATETIME()"),
        (
            "auth_challenges",
            "DELETE FROM auth_challenges WHERE expires_at<DATEADD(day,-1,SYSUTCDATETIME())",
        ),
        (
            "email_tokens",
            "DELETE FROM email_tokens WHERE expires_at<DATEADD(day,-1,SYSUTCDATETIME())",
        ),
    ):
        counts[table] = db.execute(statement).rowcount
    return counts


if __name__ == "__main__":
    with connection() as db:
        print("Registros temporales eliminados:", maintain(db))
