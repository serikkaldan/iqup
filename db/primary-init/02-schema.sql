-- =====================================================================
-- IQUP интеллектуалды сайысы — дерекқор сұлбасы (PostgreSQL 17)
-- Барлық кестелер primary серверде жасалады, standby-ға WAL арқылы көшеді.
-- =====================================================================

-- ---------- Университеттер ----------
CREATE TABLE universities (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(20)  UNIQUE NOT NULL CHECK (code ~ '^[a-z][a-z0-9_]{1,19}$'),
    short_name  VARCHAR(40)  UNIQUE NOT NULL,
    full_name   VARCHAR(200) NOT NULL,
    city        VARCHAR(60)  NOT NULL DEFAULT 'Астана',
    is_active   BOOLEAN      NOT NULL DEFAULT true,
    sort_order  SMALLINT     NOT NULL DEFAULT 0,
    description TEXT,
    founded     SMALLINT     CHECK (founded BETWEEN 1800 AND 2100),
    website     VARCHAR(200),
    logo_url    VARCHAR(300),
    logo_wide_url VARCHAR(300)
);

-- ---------- Пайдаланушылар (қатысушылар + әкімшілер) ----------
CREATE TABLE users (
    id             BIGSERIAL PRIMARY KEY,
    email          VARCHAR(160) UNIQUE NOT NULL,
    password_hash  TEXT         NOT NULL,
    full_name      VARCHAR(120) NOT NULL,
    role           VARCHAR(16)  NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
    rating         INTEGER      NOT NULL DEFAULT 0 CHECK (rating >= 0),
    university_id  INTEGER      REFERENCES universities(id) ON DELETE SET NULL,
    is_blocked     BOOLEAN      NOT NULL DEFAULT false,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    last_login_at  TIMESTAMPTZ
);
CREATE INDEX users_university_idx ON users(university_id);

-- ---------- Кіру әрекеттері (brute-force қорғанысы) ----------
CREATE TABLE auth_attempts (
    id          BIGSERIAL PRIMARY KEY,
    kind        VARCHAR(12)  NOT NULL CHECK (kind IN ('login','admin','register')),
    email       VARCHAR(160) NOT NULL DEFAULT '',
    ip          VARCHAR(45)  NOT NULL,
    success     BOOLEAN      NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX auth_attempts_email_idx ON auth_attempts(kind, email, created_at);
CREATE INDEX auth_attempts_ip_idx ON auth_attempts(kind, ip, created_at);

-- ---------- Сайт баптаулары (ойын музыкасы т.б.) ----------
CREATE TABLE site_settings (
    key         VARCHAR(60) PRIMARY KEY,
    value       TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO site_settings (key, value) VALUES ('game_music_url', NULL), ('game_music_enabled', '1');

-- ---------- Миграциялар (жаңа орнатуда бәрі орындалған деп белгіленеді) ----------
CREATE TABLE schema_migrations (
    id          VARCHAR(80) PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO schema_migrations (id) VALUES ('001_security'), ('002_site_settings'), ('003_university_profile'), ('004_news'), ('005_official_names'), ('006_logos');

-- ---------- Университетке қосылу өтінімдері (админ растайды) ----------
CREATE TABLE university_requests (
    id             BIGSERIAL PRIMARY KEY,
    user_id        BIGINT  NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    university_id  INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    student_note   VARCHAR(200),
    status         VARCHAR(12) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    admin_note     VARCHAR(300),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at     TIMESTAMPTZ,
    decided_by     BIGINT REFERENCES users(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX one_pending_request_per_user ON university_requests(user_id) WHERE status = 'pending';

-- ---------- Кезеңдер (5 кезең, баптаулары админнен өзгереді) ----------
CREATE TABLE stages (
    stage          SMALLINT PRIMARY KEY CHECK (stage BETWEEN 1 AND 9),
    name           VARCHAR(40)  NOT NULL,
    tagline        VARCHAR(200) NOT NULL,
    rules          TEXT         NOT NULL,
    kind           VARCHAR(10)  NOT NULL CHECK (kind IN ('test','open','final')),
    question_count SMALLINT     NOT NULL CHECK (question_count BETWEEN 1 AND 20),
    time_limit     SMALLINT     NOT NULL CHECK (time_limit BETWEEN 10 AND 600)
);

-- ---------- Сұрақтар базасы ----------
CREATE TABLE questions (
    id             BIGSERIAL PRIMARY KEY,
    stage          SMALLINT    NOT NULL REFERENCES stages(stage),
    qtype          VARCHAR(8)  NOT NULL CHECK (qtype IN ('test','open')),
    text           TEXT        NOT NULL,
    options        JSONB,
    correct_index  SMALLINT,
    answer         TEXT,
    explanation    TEXT,
    difficulty     SMALLINT    NOT NULL DEFAULT 2 CHECK (difficulty BETWEEN 1 AND 3),
    theme          VARCHAR(80),
    image_url      TEXT,
    audio_url      TEXT,
    mode           VARCHAR(8)  NOT NULL DEFAULT 'both' CHECK (mode IN ('both','online','offline')),
    is_active      BOOLEAN     NOT NULL DEFAULT true,
    source         VARCHAR(120),
    note           VARCHAR(300),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT test_has_options CHECK (
        qtype <> 'test' OR (options IS NOT NULL AND jsonb_typeof(options) = 'array'
                            AND correct_index IS NOT NULL AND correct_index >= 0
                            AND correct_index < jsonb_array_length(options))),
    CONSTRAINT open_has_answer CHECK (qtype <> 'open' OR (answer IS NOT NULL AND length(trim(answer)) > 0))
);
CREATE INDEX questions_stage_idx ON questions(stage, is_active, mode);

-- ---------- Онлайн ойындар ----------
CREATE TABLE games (
    id             BIGSERIAL PRIMARY KEY,
    user_id        BIGINT   NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    difficulty     SMALLINT NOT NULL CHECK (difficulty BETWEEN 1 AND 3),
    status         VARCHAR(10) NOT NULL DEFAULT 'active' CHECK (status IN ('active','finished','abandoned')),
    intro_ack      SMALLINT NOT NULL DEFAULT 0,
    summary_ack    SMALLINT NOT NULL DEFAULT 0,
    score          INTEGER  NOT NULL DEFAULT 0,
    max_score      INTEGER  NOT NULL DEFAULT 0,
    correct_count  INTEGER  NOT NULL DEFAULT 0,
    total_count    INTEGER  NOT NULL DEFAULT 0,
    rating_before  INTEGER,
    rating_delta   INTEGER  NOT NULL DEFAULT 0,
    university_id  INTEGER  REFERENCES universities(id) ON DELETE SET NULL,
    started_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at    TIMESTAMPTZ
);
CREATE INDEX games_user_idx ON games(user_id, started_at DESC);
CREATE UNIQUE INDEX one_active_game_per_user ON games(user_id) WHERE status = 'active';

CREATE TABLE game_answers (
    id            BIGSERIAL PRIMARY KEY,
    game_id       BIGINT   NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    question_id   BIGINT   REFERENCES questions(id) ON DELETE SET NULL,
    stage         SMALLINT NOT NULL,
    position      SMALLINT NOT NULL,
    time_limit    SMALLINT NOT NULL,
    q_text        TEXT     NOT NULL,           -- сұрақ мәтінінің көшірмесі (сұрақ өзгерсе де нәтиже сақталады)
    q_answer      TEXT     NOT NULL,           -- дұрыс жауаптың көшірмесі
    shown_at      TIMESTAMPTZ,
    answered_at   TIMESTAMPTZ,
    answer_text   VARCHAR(300),
    answer_index  SMALLINT,
    bet           BOOLEAN  NOT NULL DEFAULT false,
    is_correct    BOOLEAN,
    points        SMALLINT NOT NULL DEFAULT 0,
    timed_out     BOOLEAN  NOT NULL DEFAULT false,
    UNIQUE (game_id, stage, position)
);
CREATE INDEX game_answers_game_idx ON game_answers(game_id, stage, position);

-- ---------- Апелляциялар ----------
CREATE TABLE appeals (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    game_answer_id  BIGINT NOT NULL UNIQUE REFERENCES game_answers(id) ON DELETE CASCADE,
    reason          VARCHAR(1000) NOT NULL,
    status          VARCHAR(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','rejected')),
    admin_comment   VARCHAR(500),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ,
    resolved_by     BIGINT REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX appeals_status_idx ON appeals(status, created_at);

-- ---------- Сайыстар каталогы (Lab 11: products) ----------
CREATE TABLE events (
    id            BIGSERIAL PRIMARY KEY,
    slug          VARCHAR(140) UNIQUE NOT NULL CHECK (slug ~ '^[a-z0-9-]+$'),
    title         VARCHAR(140) NOT NULL,
    summary       VARCHAR(300) NOT NULL,
    description   TEXT         NOT NULL,
    audience      VARCHAR(200) NOT NULL,
    format        VARCHAR(200) NOT NULL,
    prize         VARCHAR(200),
    event_date    DATE,
    location      VARCHAR(200),
    image_url     TEXT,
    is_published  BOOLEAN NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- Жаңалықтар (өткен оффлайн сайыстар туралы, әкімші жариялайды) ----------
CREATE TABLE IF NOT EXISTS news (
    id            BIGSERIAL PRIMARY KEY,
    slug          VARCHAR(140) UNIQUE NOT NULL CHECK (slug ~ '^[a-z0-9-]+$'),
    title         VARCHAR(160) NOT NULL,
    summary       VARCHAR(300) NOT NULL,
    body          TEXT         NOT NULL DEFAULT '',
    cover_url     TEXT,
    gallery       TEXT[]       NOT NULL DEFAULT '{}',
    event_id      BIGINT REFERENCES events(id) ON DELETE SET NULL,
    happened_on   DATE,
    is_published  BOOLEAN      NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS news_published_idx ON news (is_published, happened_on DESC NULLS LAST, id DESC);

-- ---------- Кері байланыс сауалнамасы (Lab 11: survey_responses) ----------
CREATE TABLE survey_responses (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT REFERENCES users(id) ON DELETE SET NULL,
    event_id    BIGINT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    rating      SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    intent      VARCHAR(40) NOT NULL,
    comment     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- Өткізу орындары (Lab 11: offices) ----------
CREATE TABLE venues (
    id         BIGSERIAL PRIMARY KEY,
    name       VARCHAR(120) NOT NULL,
    address    VARCHAR(240) NOT NULL,
    latitude   NUMERIC(9,6) NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude  NUMERIC(9,6) NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    phone      VARCHAR(40),
    email      VARCHAR(160)
);

-- ---------- Жоба паспорты (Lab 13: /admin/project) ----------
CREATE TABLE project_profile (
    id                SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    project_name      VARCHAR(120) NOT NULL,
    tagline           VARCHAR(200) NOT NULL,
    problem_solution  TEXT NOT NULL DEFAULT '',
    target_audience   TEXT NOT NULL DEFAULT '',
    market_analysis   TEXT NOT NULL DEFAULT '',
    competitors       TEXT NOT NULL DEFAULT '',
    tam_sam_som       TEXT NOT NULL DEFAULT '',
    mvp_conclusion    TEXT NOT NULL DEFAULT '',
    decision          VARCHAR(10) NOT NULL DEFAULT 'build' CHECK (decision IN ('build','pivot','stop')),
    next_metric       VARCHAR(300) NOT NULL DEFAULT '',
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- Оффлайн сайыс (экранға шығару режимі) ----------
CREATE TABLE live_events (
    id                BIGSERIAL PRIMARY KEY,
    title             VARCHAR(160) NOT NULL,
    subtitle          VARCHAR(200) NOT NULL DEFAULT 'Интеллектуалды сайысы',
    reveal_mode       VARCHAR(12)  NOT NULL DEFAULT 'grouped' CHECK (reveal_mode IN ('grouped','after_stage')),
    break_text        VARCHAR(300) NOT NULL DEFAULT '10 минуттық үзіліс',
    status            VARCHAR(10)  NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','live','done')),
    current_slide     INTEGER      NOT NULL DEFAULT 0,
    timer_running     BOOLEAN      NOT NULL DEFAULT false,
    timer_ends_at     TIMESTAMPTZ,
    timer_remaining   INTEGER,
    blackout          BOOLEAN      NOT NULL DEFAULT false,
    version           INTEGER      NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE live_questions (
    event_id     BIGINT   NOT NULL REFERENCES live_events(id) ON DELETE CASCADE,
    question_id  BIGINT   NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    stage        SMALLINT NOT NULL,
    position     SMALLINT NOT NULL,
    PRIMARY KEY (event_id, question_id)
);

CREATE TABLE live_teams (
    id             BIGSERIAL PRIMARY KEY,
    event_id       BIGINT NOT NULL REFERENCES live_events(id) ON DELETE CASCADE,
    name           VARCHAR(80) NOT NULL,
    university_id  INTEGER REFERENCES universities(id) ON DELETE SET NULL,
    UNIQUE (event_id, name)
);

CREATE TABLE live_scores (
    event_id  BIGINT   NOT NULL REFERENCES live_events(id) ON DELETE CASCADE,
    team_id   BIGINT   NOT NULL REFERENCES live_teams(id) ON DELETE CASCADE,
    stage     SMALLINT NOT NULL,
    points    NUMERIC(5,1) NOT NULL DEFAULT 0,
    PRIMARY KEY (event_id, team_id, stage)
);

-- =====================================================================
-- Университеттер рейтингі: студенттердің көрсеткіші бойынша
-- =====================================================================
CREATE VIEW university_ranking AS
WITH st AS (
    SELECT s.university_id, count(*) AS students, sum(s.rating) AS rating_points,
           round(avg(s.rating)) AS avg_rating
    FROM users s
    WHERE s.role = 'user' AND NOT s.is_blocked AND s.university_id IS NOT NULL
    GROUP BY s.university_id
), gm AS (
    SELECT s.university_id, count(g.id) AS games,
           round(100.0 * sum(g.score) / NULLIF(sum(g.max_score), 0)) AS accuracy
    FROM games g JOIN users s ON s.id = g.user_id
    WHERE g.status = 'finished' AND s.university_id IS NOT NULL
    GROUP BY s.university_id
)
SELECT u.id, u.code, u.short_name, u.full_name, u.sort_order,
       COALESCE(st.students, 0)::int      AS students,
       COALESCE(gm.games, 0)::int         AS games,
       COALESCE(st.rating_points, 0)::int AS rating_points,
       COALESCE(st.avg_rating, 0)::int    AS avg_rating,
       COALESCE(gm.accuracy, 0)::int      AS accuracy
FROM universities u
LEFT JOIN st ON st.university_id = u.id
LEFT JOIN gm ON gm.university_id = u.id
WHERE u.is_active;

-- =====================================================================
-- Әр университеттің дербес деректер базасы:
-- университет қосылғанда uni_<code> схемасы мен көріністері автоматты жасалады.
-- =====================================================================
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
    -- қосымшаның шектеулі рөлі бар болса, оқуға рұқсат беру
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = current_setting('iqup.app_role', true)) THEN
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', sch, current_setting('iqup.app_role'));
        EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I', sch, current_setting('iqup.app_role'));
    END IF;
END $fn$;

CREATE OR REPLACE FUNCTION universities_after_insert() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    PERFORM create_university_schema(NEW.code);
    RETURN NEW;
END $fn$;

CREATE TRIGGER universities_schema_trg AFTER INSERT ON universities
FOR EACH ROW EXECUTE FUNCTION universities_after_insert();
