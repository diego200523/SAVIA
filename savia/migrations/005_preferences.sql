IF OBJECT_ID('dbo.user_preferences','U') IS NULL
    CREATE TABLE dbo.user_preferences (
        user_id int PRIMARY KEY REFERENCES dbo.users(id),
        activity_reminders bit NOT NULL DEFAULT 1,
        recent_notices bit NOT NULL DEFAULT 1
    );
