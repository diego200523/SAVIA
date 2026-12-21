"""Métricas agregadas y alertas sin almacenar contenido de solicitudes."""

import os
import shutil

import pyodbc
from database import connection, one, rows


def upsert_alert(db, category, severity, message, occurrences):
    active = one(
        db,
        """SELECT id,occurrences FROM security_alerts WITH (UPDLOCK,HOLDLOCK)
        WHERE category=? AND resolved_at IS NULL""",
        category,
    )
    if active:
        if occurrences > active["occurrences"]:
            db.execute(
                "UPDATE security_alerts SET occurrences=?,last_detected_at=SYSUTCDATETIME() WHERE id=?",
                occurrences,
                active["id"],
            )
        return False
    if one(
        db,
        """SELECT TOP 1 id FROM security_alerts WHERE category=?
        AND resolved_at>DATEADD(minute,-10,SYSUTCDATETIME()) AND occurrences>=?""",
        category,
        occurrences,
    ):
        return False
    db.execute(
        "INSERT INTO security_alerts(category,severity,message,occurrences) VALUES (?,?,?,?)",
        category,
        severity,
        message,
        occurrences,
    )
    return True


def detect_alerts(db, route, status, latency):
    alerts = []
    checks = []
    if route.startswith("/api/auth/") and status >= 400:
        checks.append(
            (
                "AUTH_FAILURES",
                "ALTA",
                "Cinco o más fallos de autenticación en diez minutos.",
                5,
                """SELECT COUNT(*) AS total FROM audit_logs WHERE action IN
            ('AUTH_LOGIN_FAILED','MFA_FAILED','REAUTH_FAILED','MFA_REPLACE_FAILED')
            AND created_at>DATEADD(minute,-10,SYSUTCDATETIME())""",
            )
        )
    if status == 403 and (
        route.startswith("/api/admin/") or route.startswith("/api/security/")
    ):
        checks.append(
            (
                "PRIVILEGE_DENIED",
                "ALTA",
                "Accesos administrativos rechazados repetidamente.",
                3,
                """SELECT COALESCE(SUM(requests),0) AS total FROM api_metrics
            WHERE (route LIKE '/api/admin/%' OR route LIKE '/api/security/%') AND status_code=403
            AND bucket>=DATEADD(minute,-10,SYSUTCDATETIME())""",
            )
        )
    if route.startswith("/api/admin/users") and status < 400:
        checks.append(
            (
                "PRIVILEGE_CHANGE",
                "CRITICA",
                "Se modificaron privilegios de una cuenta.",
                1,
                """SELECT COUNT(*) AS total FROM audit_logs WHERE action='PRIVILEGE_CHANGED'
            AND created_at>DATEADD(minute,-10,SYSUTCDATETIME())""",
            )
        )
    if status >= 500:
        checks.append(
            (
                "API_ERRORS",
                "CRITICA",
                "Tres o más errores de servidor en cinco minutos.",
                3,
                """SELECT COALESCE(SUM(requests),0) AS total FROM api_metrics WHERE status_code>=500
            AND bucket>=DATEADD(minute,-5,SYSUTCDATETIME())""",
            )
        )
    if route.endswith("/submit") and status in (422, 503):
        checks.append(
            (
                "FILE_SECURITY",
                "ALTA",
                "La inspección rechazó o no pudo certificar una entrega.",
                1,
                """SELECT COUNT(*) AS total FROM audit_logs WHERE action IN ('FILE_REJECTED','FILE_SCAN_FAILED')
            AND created_at>DATEADD(minute,-10,SYSUTCDATETIME())""",
            )
        )
    for category, severity, message, threshold, query in checks:
        count = one(db, query)["total"]
        if count >= threshold and upsert_alert(db, category, severity, message, count):
            alerts.append((severity, message))
    if latency >= 1500 and not route.endswith(("/submit", "/file")):
        slow = one(
            db,
            """SELECT COALESCE(SUM(requests),0) AS total, COALESCE(SUM(latency_ms),0) AS elapsed
            FROM api_metrics WHERE bucket>=DATEADD(minute,-5,SYSUTCDATETIME())
            AND route NOT LIKE '%/submit' AND route NOT LIKE '%/file'""",
        )
        if slow["total"] >= 10 and slow["elapsed"] / slow["total"] >= 1500:
            message = (
                "Latencia promedio de la API superior a 1,5 segundos en cinco minutos."
            )
            if upsert_alert(db, "API_LATENCY", "ALTA", message, slow["total"]):
                alerts.append(("ALTA", message))
    return alerts


def record_request(route, method, status, latency):
    route = (route or "unmatched")[:160]
    method = (
        method
        if method in ("GET", "POST", "PATCH", "DELETE", "PUT", "HEAD", "OPTIONS")
        else "OTHER"
    )
    latency = min(max(int(latency), 0), 3600000)
    with connection() as db:
        db.execute(
            """DECLARE @bucket datetime2(0)=DATEADD(minute,DATEDIFF(minute,'20000101',SYSUTCDATETIME()),'20000101');
            UPDATE api_metrics WITH (UPDLOCK,HOLDLOCK) SET requests=requests+1,latency_ms=latency_ms+?,
                peak_ms=CASE WHEN peak_ms<? THEN ? ELSE peak_ms END
            WHERE bucket=@bucket AND route=? AND method=? AND status_code=?;
            IF @@ROWCOUNT=0 INSERT INTO api_metrics VALUES (@bucket,?,?,?,1,?,?)""",
            latency,
            latency,
            latency,
            route,
            method,
            status,
            route,
            method,
            status,
            latency,
            latency,
        )
    with connection() as db:
        return detect_alerts(db, route, status, latency)


def metrics(db):
    recent = one(
        db,
        """SELECT COALESCE(SUM(requests),0) AS requests,
        COALESCE(SUM(CASE WHEN status_code>=500 THEN requests ELSE 0 END),0) AS errors,
        COALESCE(SUM(latency_ms),0) AS elapsed,COALESCE(MAX(peak_ms),0) AS peak
        FROM api_metrics WHERE bucket>=DATEADD(hour,-24,SYSUTCDATETIME())""",
    )
    slow_routes = rows(
        db,
        """SELECT TOP (5) route,SUM(requests) AS requests,
        CAST(SUM(latency_ms) AS float)/SUM(requests) AS avg_ms
        FROM api_metrics WHERE bucket>=DATEADD(hour,-24,SYSUTCDATETIME())
        GROUP BY route ORDER BY avg_ms DESC,route""",
    )
    storage = one(
        db,
        "SELECT SUM(CAST(size AS bigint))*8192 AS database_bytes FROM sys.database_files",
    )
    attachments = one(
        db,
        "SELECT COALESCE(SUM(CAST(file_size AS bigint)),0) AS attachment_bytes FROM submissions WHERE file_data IS NOT NULL",
    )
    disk = shutil.disk_usage(os.path.abspath(os.path.dirname(__file__)))
    count = recent["requests"]
    return {
        "requests": count,
        "server_errors": recent["errors"],
        "response_success_pct": round(100 * (count - recent["errors"]) / count, 2)
        if count
        else None,
        "avg_ms": round(recent["elapsed"] / count, 1) if count else None,
        "peak_ms": recent["peak"],
        "database_bytes": storage["database_bytes"],
        "attachment_bytes": attachments["attachment_bytes"],
        "app_volume_free_bytes": disk.free,
        "slow_routes": slow_routes,
    }


def last_backup():
    try:
        with connection() as db:
            record = one(
                db,
                """SELECT DATEDIFF(hour,MAX(backup_finish_date),GETDATE()) AS backup_age_hours
                FROM msdb.dbo.backupset WHERE database_name=DB_NAME() AND type='D'""",
            )
            return record["backup_age_hours"]
    except pyodbc.Error:
        return None


def alerts(db):
    return rows(
        db,
        """SELECT TOP (100) id,category,severity,message,occurrences,created_at,last_detected_at,
        acknowledged_at,resolved_at FROM security_alerts
        ORDER BY CASE WHEN resolved_at IS NULL THEN 0 ELSE 1 END,last_detected_at DESC,id DESC""",
    )
