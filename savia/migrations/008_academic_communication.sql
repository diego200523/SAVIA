ALTER TABLE dbo.user_preferences ADD academic_reminders bit NOT NULL CONSTRAINT df_user_preferences_academic DEFAULT 1;
ALTER TABLE dbo.tutoring_requests ADD followup nvarchar(2000) NULL,followup_at datetime2 NULL;
CREATE TABLE dbo.course_messages (
    id int IDENTITY PRIMARY KEY,
    course_id int NOT NULL REFERENCES dbo.courses(id),
    sender_id int NOT NULL REFERENCES dbo.users(id),
    recipient_id int NOT NULL REFERENCES dbo.users(id),
    body nvarchar(4000) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    read_at datetime2 NULL,
    CHECK(sender_id<>recipient_id)
);
CREATE INDEX idx_course_messages_sender ON dbo.course_messages(sender_id,id);
CREATE INDEX idx_course_messages_recipient ON dbo.course_messages(recipient_id,read_at,id);
CREATE TABLE dbo.message_reports (
    id int IDENTITY PRIMARY KEY,
    message_id int NOT NULL REFERENCES dbo.course_messages(id),
    reporter_id int NOT NULL REFERENCES dbo.users(id),
    reason nvarchar(500) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    resolved_at datetime2 NULL,
    resolved_by int NULL REFERENCES dbo.users(id),
    UNIQUE(message_id,reporter_id)
);
