IF COL_LENGTH('dbo.submissions', 'file_sha256') IS NULL
    ALTER TABLE dbo.submissions ADD file_sha256 char(64) NULL;

IF COL_LENGTH('dbo.submissions', 'file_scan_status') IS NULL
    ALTER TABLE dbo.submissions ADD file_scan_status varchar(12) NULL;

IF COL_LENGTH('dbo.submissions', 'file_scanned_at') IS NULL
    ALTER TABLE dbo.submissions ADD file_scanned_at datetime2 NULL;

IF COL_LENGTH('dbo.submissions', 'file_scan_engine') IS NULL
    ALTER TABLE dbo.submissions ADD file_scan_engine varchar(32) NULL;

IF COL_LENGTH('dbo.submissions', 'record_version') IS NULL
    ALTER TABLE dbo.submissions ADD record_version rowversion;

IF OBJECT_ID('dbo.operation_limits', 'U') IS NULL
    CREATE TABLE dbo.operation_limits (
        rate_key char(64) PRIMARY KEY,
        attempts int NOT NULL CHECK (attempts>0),
        expires_at datetime2 NOT NULL
    );

IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name='ck_savia_submission_file_size')
    ALTER TABLE dbo.submissions WITH CHECK ADD CONSTRAINT ck_savia_submission_file_size
        CHECK (file_data IS NULL OR (file_size IS NOT NULL AND file_size=DATALENGTH(file_data)
            AND file_size BETWEEN 1 AND 5242880));

IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name='ck_savia_submission_scan')
    EXEC(N'ALTER TABLE dbo.submissions WITH CHECK ADD CONSTRAINT ck_savia_submission_scan CHECK (
        file_scan_status IS NULL OR
        (file_data IS NOT NULL AND file_scan_status IN (''CLEAN'',''BLOCKED'') AND
            (file_scan_status<>''CLEAN'' OR
                (file_sha256 IS NOT NULL AND file_storage_key IS NOT NULL AND
                 file_scanned_at IS NOT NULL AND file_scan_engine IS NOT NULL))))');

IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name='ck_savia_assignment_max_score')
    ALTER TABLE dbo.assignments WITH CHECK ADD CONSTRAINT ck_savia_assignment_max_score
        CHECK (max_score>0 AND max_score<=10000);

IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name='ck_savia_submission_score')
    ALTER TABLE dbo.submissions WITH CHECK ADD CONSTRAINT ck_savia_submission_score
        CHECK (score IS NULL OR (score>=0 AND score<=10000));

IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name='ck_savia_lesson_values')
    ALTER TABLE dbo.lessons WITH CHECK ADD CONSTRAINT ck_savia_lesson_values
        CHECK (duration_minutes>0 AND position>0);

IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name='ck_savia_module_position')
    ALTER TABLE dbo.modules WITH CHECK ADD CONSTRAINT ck_savia_module_position CHECK (position>0);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_savia_submissions_student' AND object_id=OBJECT_ID('dbo.submissions'))
    CREATE INDEX idx_savia_submissions_student ON dbo.submissions(student_id, assignment_id) INCLUDE(file_size);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_savia_storage_key' AND object_id=OBJECT_ID('dbo.submissions'))
    EXEC(N'CREATE UNIQUE INDEX idx_savia_storage_key ON dbo.submissions(file_storage_key)
        WHERE file_storage_key IS NOT NULL AND file_scan_status=''CLEAN''');

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_savia_operation_expiry' AND object_id=OBJECT_ID('dbo.operation_limits'))
    CREATE INDEX idx_savia_operation_expiry ON dbo.operation_limits(expires_at);
