IF COL_LENGTH('dbo.users', 'email_verified_at') IS NULL
    ALTER TABLE dbo.users ADD email_verified_at datetime2 NULL;

IF COL_LENGTH('dbo.sessions', 'mfa_verified_at') IS NULL
    ALTER TABLE dbo.sessions ADD mfa_verified_at datetime2 NULL;

IF COL_LENGTH('dbo.sessions', 'reauthenticated_at') IS NULL
    ALTER TABLE dbo.sessions ADD reauthenticated_at datetime2 NULL;

IF OBJECT_ID('dbo.mfa_credentials', 'U') IS NULL
    CREATE TABLE dbo.mfa_credentials (
        user_id int PRIMARY KEY REFERENCES dbo.users(id),
        secret_cipher varchar(512) NOT NULL,
        last_counter bigint NOT NULL DEFAULT -1,
        enabled_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
    );

IF OBJECT_ID('dbo.mfa_recovery_codes', 'U') IS NULL
    CREATE TABLE dbo.mfa_recovery_codes (
        user_id int NOT NULL REFERENCES dbo.users(id),
        code_hash char(64) NOT NULL,
        used_at datetime2 NULL,
        PRIMARY KEY(user_id, code_hash)
    );

IF OBJECT_ID('dbo.auth_challenges', 'U') IS NULL
    CREATE TABLE dbo.auth_challenges (
        token_hash char(64) PRIMARY KEY,
        user_id int NOT NULL REFERENCES dbo.users(id),
        purpose varchar(12) NOT NULL CHECK (purpose IN ('MFA','ENROLL','REPLACE')),
        secret_cipher varchar(512) NULL,
        attempts int NOT NULL DEFAULT 0,
        expires_at datetime2 NOT NULL,
        used_at datetime2 NULL
    );

IF OBJECT_ID('dbo.email_tokens', 'U') IS NULL
    CREATE TABLE dbo.email_tokens (
        token_hash char(64) PRIMARY KEY,
        user_id int NOT NULL REFERENCES dbo.users(id),
        email nvarchar(160) NOT NULL,
        purpose varchar(12) NOT NULL CHECK (purpose IN ('VERIFY','RESET')),
        expires_at datetime2 NOT NULL,
        used_at datetime2 NULL
    );

IF OBJECT_ID('dbo.account_notifications', 'U') IS NULL
    CREATE TABLE dbo.account_notifications (
        id bigint IDENTITY PRIMARY KEY,
        user_id int NOT NULL REFERENCES dbo.users(id),
        message nvarchar(300) NOT NULL,
        created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
    );

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_auth_challenges_user' AND object_id=OBJECT_ID('dbo.auth_challenges'))
    CREATE INDEX idx_auth_challenges_user ON dbo.auth_challenges(user_id, expires_at);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_email_tokens_user' AND object_id=OBJECT_ID('dbo.email_tokens'))
    CREATE INDEX idx_email_tokens_user ON dbo.email_tokens(user_id, purpose, expires_at);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='idx_account_notifications_user' AND object_id=OBJECT_ID('dbo.account_notifications'))
    CREATE INDEX idx_account_notifications_user ON dbo.account_notifications(user_id, id DESC);
