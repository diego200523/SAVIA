CREATE TABLE dbo.support_tickets (
    id int IDENTITY PRIMARY KEY,
    requester_id int NOT NULL REFERENCES dbo.users(id),
    category varchar(20) NOT NULL CHECK(category IN ('ACCESO','CURSOS','TECNICO','OTRO')),
    title nvarchar(200) NOT NULL,
    status varchar(12) NOT NULL DEFAULT 'ABIERTA' CHECK(status IN ('ABIERTA','EN_CURSO','RESUELTA')),
    assigned_to int NULL REFERENCES dbo.users(id),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE dbo.support_messages (
    id int IDENTITY PRIMARY KEY,
    ticket_id int NOT NULL REFERENCES dbo.support_tickets(id),
    author_id int NOT NULL REFERENCES dbo.users(id),
    body nvarchar(4000) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE INDEX idx_support_requester ON dbo.support_tickets(requester_id,updated_at);
CREATE INDEX idx_support_messages ON dbo.support_messages(ticket_id,id);
CREATE TABLE dbo.library_resources (
    id int IDENTITY PRIMARY KEY,
    course_id int NOT NULL REFERENCES dbo.courses(id),
    author_id int NOT NULL REFERENCES dbo.users(id),
    title nvarchar(200) NOT NULL,
    topic nvarchar(120) NOT NULL,
    resource_type varchar(10) NOT NULL CHECK(resource_type IN ('LECTURA','VIDEO','RECURSO')),
    body nvarchar(max) NOT NULL,
    revision int NOT NULL DEFAULT 1,
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE dbo.library_versions (
    resource_id int NOT NULL REFERENCES dbo.library_resources(id),
    revision int NOT NULL,
    title nvarchar(200) NOT NULL,
    topic nvarchar(120) NOT NULL,
    resource_type varchar(10) NOT NULL CHECK(resource_type IN ('LECTURA','VIDEO','RECURSO')),
    body nvarchar(max) NOT NULL,
    author_id int NOT NULL REFERENCES dbo.users(id),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    PRIMARY KEY(resource_id,revision)
);
CREATE INDEX idx_library_course ON dbo.library_resources(course_id,id);
CREATE TABLE dbo.tutoring_slots (
    id int IDENTITY PRIMARY KEY,
    course_id int NOT NULL REFERENCES dbo.courses(id),
    teacher_id int NOT NULL REFERENCES dbo.users(id),
    topic nvarchar(200) NOT NULL,
    starts_at datetime2(0) NOT NULL,
    duration_minutes int NOT NULL CHECK(duration_minutes BETWEEN 15 AND 120),
    capacity int NOT NULL CHECK(capacity BETWEEN 1 AND 30),
    cancelled_at datetime2 NULL,
    UNIQUE(teacher_id,starts_at)
);
CREATE TABLE dbo.tutoring_requests (
    id int IDENTITY PRIMARY KEY,
    slot_id int NOT NULL REFERENCES dbo.tutoring_slots(id),
    student_id int NOT NULL REFERENCES dbo.users(id),
    reason nvarchar(1000) NOT NULL,
    status varchar(12) NOT NULL DEFAULT 'PENDIENTE' CHECK(status IN ('PENDIENTE','ACEPTADA','RECHAZADA','CANCELADA','ASISTIO','AUSENTE')),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    UNIQUE(slot_id,student_id)
);
CREATE INDEX idx_tutoring_course ON dbo.tutoring_slots(course_id,starts_at);
CREATE TABLE dbo.forum_threads (
    id int IDENTITY PRIMARY KEY,
    course_id int NOT NULL REFERENCES dbo.courses(id),
    author_id int NOT NULL REFERENCES dbo.users(id),
    title nvarchar(200) NOT NULL,
    closed bit NOT NULL DEFAULT 0,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE dbo.forum_posts (
    id int IDENTITY PRIMARY KEY,
    thread_id int NOT NULL REFERENCES dbo.forum_threads(id),
    author_id int NOT NULL REFERENCES dbo.users(id),
    body nvarchar(4000) NOT NULL,
    hidden bit NOT NULL DEFAULT 0,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE dbo.forum_reports (
    id int IDENTITY PRIMARY KEY,
    post_id int NOT NULL REFERENCES dbo.forum_posts(id),
    reporter_id int NOT NULL REFERENCES dbo.users(id),
    reason nvarchar(500) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    resolved_at datetime2 NULL,
    resolved_by int NULL REFERENCES dbo.users(id),
    UNIQUE(post_id,reporter_id)
);
CREATE INDEX idx_forum_course ON dbo.forum_threads(course_id,id);
CREATE INDEX idx_forum_posts ON dbo.forum_posts(thread_id,id);
CREATE TABLE dbo.attendance_records (
    course_id int NOT NULL REFERENCES dbo.courses(id),
    student_id int NOT NULL REFERENCES dbo.users(id),
    class_date date NOT NULL,
    status varchar(12) NOT NULL CHECK(status IN ('PRESENTE','AUSENTE','JUSTIFICADA')),
    marked_by int NOT NULL REFERENCES dbo.users(id),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    PRIMARY KEY(course_id,student_id,class_date)
);
