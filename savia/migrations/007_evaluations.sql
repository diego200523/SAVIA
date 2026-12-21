CREATE TABLE dbo.quizzes (
    id int IDENTITY PRIMARY KEY,
    course_id int NOT NULL REFERENCES dbo.courses(id),
    created_by int NOT NULL REFERENCES dbo.users(id),
    title nvarchar(200) NOT NULL,
    instructions nvarchar(2000) NOT NULL,
    closes_at datetime2(0) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE dbo.quiz_questions (
    id int IDENTITY PRIMARY KEY,
    quiz_id int NOT NULL REFERENCES dbo.quizzes(id),
    position int NOT NULL,
    prompt nvarchar(1000) NOT NULL,
    options_json nvarchar(max) NOT NULL CHECK(ISJSON(options_json)=1),
    correct_index int NOT NULL CHECK(correct_index BETWEEN 0 AND 4),
    UNIQUE(quiz_id,position)
);
CREATE TABLE dbo.quiz_attempts (
    id int IDENTITY PRIMARY KEY,
    quiz_id int NOT NULL REFERENCES dbo.quizzes(id),
    student_id int NOT NULL REFERENCES dbo.users(id),
    correct_count int NOT NULL,
    question_count int NOT NULL CHECK(question_count BETWEEN 1 AND 20),
    submitted_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    UNIQUE(quiz_id,student_id),
    CHECK(correct_count BETWEEN 0 AND question_count)
);
CREATE TABLE dbo.quiz_answers (
    attempt_id int NOT NULL REFERENCES dbo.quiz_attempts(id),
    question_id int NOT NULL REFERENCES dbo.quiz_questions(id),
    selected_index int NOT NULL CHECK(selected_index BETWEEN 0 AND 4),
    PRIMARY KEY(attempt_id,question_id)
);
CREATE INDEX idx_quiz_course ON dbo.quizzes(course_id,id);
