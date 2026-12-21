import os
from contextlib import contextmanager

import pyodbc


@contextmanager
def connection():
    settings = os.environ.get("SAVIA_SQL_CONNECTION")
    if not settings:
        raise RuntimeError("Configura SAVIA_SQL_CONNECTION antes de iniciar SAVIA.")
    db = pyodbc.connect(settings, timeout=5)
    try:
        db.execute("SET XACT_ABORT ON")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def rows(db, sql, *params):
    cursor = db.cursor()
    try:
        cursor.execute(sql, params)
        keys = [column[0] for column in cursor.description]
        return [dict(zip(keys, record)) for record in cursor.fetchall()]
    finally:
        cursor.close()


def one(db, sql, *params):
    results = rows(db, sql, *params)
    return results[0] if results else None
