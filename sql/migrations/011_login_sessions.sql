-- Execute with psql -v app_role=nd_app -v ON_ERROR_STOP=1 on a backed-up database.
BEGIN;
SET LOCAL search_path=public,pg_temp;
SET LOCAL lock_timeout='5s';
CREATE TABLE IF NOT EXISTS login_sessions (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    issued_at bigint NOT NULL,
    expires_at bigint NOT NULL,
    binding bytea NOT NULL CHECK (octet_length(binding) = 32),
    CONSTRAINT ck_session_lifetime CHECK (expires_at BETWEEN issued_at AND issued_at + 7200)
);
CREATE INDEX IF NOT EXISTS ix_login_sessions_user ON login_sessions(user_id);
CREATE INDEX IF NOT EXISTS ix_login_sessions_expiry ON login_sessions(expires_at);

REVOKE ALL ON login_sessions FROM PUBLIC;
GRANT SELECT, INSERT, DELETE ON login_sessions TO :"app_role";
COMMIT;
