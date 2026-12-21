IF OBJECT_ID('dbo.api_metrics', 'U') IS NULL
    CREATE TABLE dbo.api_metrics (
        bucket datetime2(0) NOT NULL, route varchar(160) NOT NULL, method varchar(8) NOT NULL,
        status_code smallint NOT NULL, requests bigint NOT NULL, latency_ms bigint NOT NULL, peak_ms int NOT NULL,
        PRIMARY KEY(bucket,route,method,status_code), CHECK(requests>0 AND latency_ms>=0 AND peak_ms>=0)
    );
IF OBJECT_ID('dbo.security_alerts', 'U') IS NULL
    CREATE TABLE dbo.security_alerts (
        id bigint IDENTITY PRIMARY KEY, category varchar(40) NOT NULL,
        severity varchar(12) NOT NULL CHECK(severity IN ('MEDIA','ALTA','CRITICA')),
        message nvarchar(300) NOT NULL, occurrences bigint NOT NULL CHECK(occurrences>0),
        created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
        last_detected_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
        acknowledged_at datetime2 NULL, acknowledged_by int NULL REFERENCES dbo.users(id),
        resolved_at datetime2 NULL, resolved_by int NULL REFERENCES dbo.users(id)
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_security_alerts_open' AND object_id=OBJECT_ID('dbo.security_alerts'))
    CREATE UNIQUE INDEX idx_security_alerts_open ON dbo.security_alerts(category) WHERE resolved_at IS NULL;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_audit_action_time' AND object_id=OBJECT_ID('dbo.audit_logs'))
    CREATE INDEX idx_audit_action_time ON dbo.audit_logs(action,created_at);
IF OBJECT_ID('dbo.savia_audit_append_only','TR') IS NULL
    EXEC(N'CREATE TRIGGER dbo.savia_audit_append_only ON dbo.audit_logs
        INSTEAD OF UPDATE, DELETE AS BEGIN SET NOCOUNT ON;
            THROW 51001, ''La bitacora de seguridad es de solo adicion.'', 1;
        END');
