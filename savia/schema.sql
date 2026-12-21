CREATE TABLE users (
 id int IDENTITY PRIMARY KEY, full_name nvarchar(120) NOT NULL,
 email nvarchar(160) NOT NULL UNIQUE, password_hash varchar(255) NOT NULL,
 role varchar(20) NOT NULL CHECK (role IN ('ESTUDIANTE','DOCENTE','ADMINISTRATIVO','SUPERADMIN')),
 status varchar(12) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SUSPENDED')),
 department nvarchar(120) NOT NULL DEFAULT '', failed_login_attempts int NOT NULL DEFAULT 0,
 locked_until datetime2 NULL, created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
 updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE sessions (
 id int IDENTITY PRIMARY KEY, user_id int NOT NULL REFERENCES users(id),
 token_hash char(64) NOT NULL UNIQUE, csrf_token varchar(64) NOT NULL,
 ip_address nvarchar(64) NOT NULL, user_agent nvarchar(180) NOT NULL,
 created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
 last_seen_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
 expires_at datetime2 NOT NULL, revoked_at datetime2 NULL
);
CREATE TABLE courses (
 id int IDENTITY PRIMARY KEY, code nvarchar(50) NOT NULL UNIQUE, title nvarchar(200) NOT NULL,
 description nvarchar(max) NOT NULL, category nvarchar(120) NOT NULL, period nvarchar(50) NOT NULL,
 teacher_id int NOT NULL REFERENCES users(id),
 status varchar(12) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','ARCHIVED')),
 created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE enrollments (
 id int IDENTITY PRIMARY KEY, course_id int NOT NULL REFERENCES courses(id),
 student_id int NOT NULL REFERENCES users(id), enrolled_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
 UNIQUE(course_id, student_id)
);
CREATE TABLE modules (
 id int IDENTITY PRIMARY KEY, course_id int NOT NULL REFERENCES courses(id),
 title nvarchar(200) NOT NULL, summary nvarchar(max) NOT NULL DEFAULT '',
 position int NOT NULL DEFAULT 1, created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE lessons (
 id int IDENTITY PRIMARY KEY, module_id int NOT NULL REFERENCES modules(id),
 title nvarchar(200) NOT NULL, content_type varchar(10) NOT NULL CHECK (content_type IN ('LECTURA','VIDEO','RECURSO')),
 content_body nvarchar(max) NOT NULL, duration_minutes int NOT NULL DEFAULT 15,
 position int NOT NULL DEFAULT 1, created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE assignments (
 id int IDENTITY PRIMARY KEY, course_id int NOT NULL REFERENCES courses(id),
 title nvarchar(200) NOT NULL, instructions nvarchar(max) NOT NULL,
 due_date date NOT NULL, max_score float NOT NULL DEFAULT 100,
 created_by int NOT NULL REFERENCES users(id), created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE submissions (
 id int IDENTITY PRIMARY KEY, assignment_id int NOT NULL REFERENCES assignments(id),
 student_id int NOT NULL REFERENCES users(id), content nvarchar(max) NOT NULL,
 attachment_url nvarchar(500), score float, feedback nvarchar(max), graded_by int REFERENCES users(id),
 submitted_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(), graded_at datetime2,
 file_name nvarchar(255), file_size int, file_storage_key nvarchar(255), file_data varbinary(max),
 UNIQUE(assignment_id, student_id)
);
CREATE TABLE announcements (
 id int IDENTITY PRIMARY KEY, course_id int REFERENCES courses(id),
 author_id int NOT NULL REFERENCES users(id), title nvarchar(200) NOT NULL, body nvarchar(max) NOT NULL,
 priority varchar(12) NOT NULL DEFAULT 'NORMAL' CHECK (priority IN ('NORMAL','IMPORTANTE')),
 created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE audit_logs (
 id int IDENTITY PRIMARY KEY, actor_id int, actor_email nvarchar(160) NOT NULL,
 actor_role varchar(20) NOT NULL, action varchar(80) NOT NULL, target_type varchar(40) NOT NULL,
 target_id nvarchar(255), ip_address nvarchar(64) NOT NULL, details_json nvarchar(max) NOT NULL DEFAULT '{}',
 created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE lesson_progress (
 id int IDENTITY PRIMARY KEY, user_id int NOT NULL REFERENCES users(id),
 lesson_id int NOT NULL REFERENCES lessons(id), completed_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
 UNIQUE(user_id, lesson_id)
);
CREATE TABLE login_limits (
 rate_key char(64) PRIMARY KEY, attempts int NOT NULL, expires_at datetime2 NOT NULL
);
CREATE INDEX idx_sessions_user ON sessions(user_id);
CREATE INDEX idx_enrollments_student ON enrollments(student_id);
CREATE INDEX idx_audit_created ON audit_logs(created_at DESC);
