-- Brute-force қорғанысы: кіру/тіркелу әрекеттері
CREATE TABLE IF NOT EXISTS auth_attempts (
    id          BIGSERIAL PRIMARY KEY,
    kind        VARCHAR(12)  NOT NULL CHECK (kind IN ('login','admin','register')),
    email       VARCHAR(160) NOT NULL DEFAULT '',
    ip          VARCHAR(45)  NOT NULL,
    success     BOOLEAN      NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS auth_attempts_email_idx ON auth_attempts(kind, email, created_at);
CREATE INDEX IF NOT EXISTS auth_attempts_ip_idx ON auth_attempts(kind, ip, created_at);

CREATE OR REPLACE FUNCTION create_university_schema(p_code text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $fn$
DECLARE
    sch text := 'uni_' || p_code;
BEGIN
    EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', sch);
    EXECUTE format($v$
        CREATE OR REPLACE VIEW %I.students AS
        SELECT s.id, s.full_name, s.email, s.rating, s.created_at
        FROM public.users s JOIN public.universities u ON u.id = s.university_id
        WHERE u.code = %L AND s.role = 'user'$v$, sch, p_code);
    EXECUTE format($v$
        CREATE OR REPLACE VIEW %I.results AS
        SELECT g.id AS game_id, s.id AS student_id, s.full_name, g.difficulty, g.score, g.max_score,
               g.correct_count, g.total_count, g.rating_delta, g.finished_at
        FROM public.games g JOIN public.users s ON s.id = g.user_id
        JOIN public.universities u ON u.id = s.university_id
        WHERE u.code = %L AND g.status = 'finished'$v$, sch, p_code);
    EXECUTE format($v$
        CREATE OR REPLACE VIEW %I.requests AS
        SELECT r.id, r.user_id, s.full_name, s.email, r.status, r.student_note, r.created_at, r.decided_at
        FROM public.university_requests r JOIN public.users s ON s.id = r.user_id
        JOIN public.universities u ON u.id = r.university_id
        WHERE u.code = %L$v$, sch, p_code);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = current_setting('iqup.app_role', true)) THEN
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', sch, current_setting('iqup.app_role'));
        EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I', sch, current_setting('iqup.app_role'));
    END IF;
END $fn$;
