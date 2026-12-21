"""Certifica los adjuntos importados sin reemplazar ni eliminar sus datos."""

import secrets

import pyodbc

from database import connection, one, rows
from file_security import PDFRejected, ScanUnavailable, verify_pdf


def review():
    with connection() as db:
        pending = rows(
            db,
            "SELECT id FROM submissions WHERE file_data IS NOT NULL AND file_scan_status IS NULL ORDER BY id",
        )
    results = {"verificados": 0, "bloqueados": 0, "pendientes": 0}
    for item in pending:
        with connection() as db:
            lock = one(
                db,
                """DECLARE @result int;
                EXEC @result=sp_getapplock @Resource='SAVIA_PDF_SCANNER', @LockMode='Exclusive',
                    @LockOwner='Transaction', @LockTimeout=0;
                SELECT @result AS result;""",
            )
            if lock["result"] < 0:
                results["pendientes"] += 1
                continue
            row = one(
                db,
                """SELECT id,file_data,record_version FROM submissions
                WHERE id=? AND file_data IS NOT NULL AND file_scan_status IS NULL""",
                item["id"],
            )
            if not row:
                continue
            version = pyodbc.Binary(bytes(row["record_version"]))
            try:
                verified = verify_pdf(bytes(row["file_data"]))
            except PDFRejected:
                changed = db.execute(
                    """UPDATE submissions SET file_scan_status='BLOCKED',file_scanned_at=SYSUTCDATETIME()
                    WHERE id=? AND record_version=?""",
                    row["id"],
                    version,
                ).rowcount
                outcome = "bloqueados"
                event = "FILE_BLOCKED"
            except ScanUnavailable:
                results["pendientes"] += 1
                continue
            else:
                changed = db.execute(
                    """UPDATE submissions SET file_scan_status='CLEAN',
                    file_scan_engine=?,file_sha256=?,file_storage_key=?,file_scanned_at=SYSUTCDATETIME()
                    WHERE id=? AND record_version=?""",
                    verified.engine,
                    verified.digest,
                    secrets.token_hex(24),
                    row["id"],
                    version,
                ).rowcount
                outcome = "verificados"
                event = "FILE_VERIFIED"
            if not changed:
                results["pendientes"] += 1
                continue
            db.execute(
                """INSERT INTO audit_logs(actor_email,actor_role,action,target_type,target_id,ip_address)
                VALUES ('','SYSTEM',?,'SUBMISSION',?,'')""",
                event,
                str(row["id"]),
            )
            results[outcome] += 1
    return results


if __name__ == "__main__":
    print("Revisión de PDFs existentes:", review())
