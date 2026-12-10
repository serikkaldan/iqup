-- Сайыстар бөліміндегі жаңалықтар (өткен оффлайн сайыстар туралы)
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
INSERT INTO news (slug, title, summary, body, cover_url, gallery, event_id)
SELECT 'iqup-oflain-saiys-korinister', 'IQUP оффлайн сайысынан көріністер',
       'Астана университеттері студенттерінің IQUP интеллектуалды сайысынан фотосуреттер.',
       'Университет командалары бір залда бес кезеңнен тұратын интеллектуалды сайыста бақ сынады.' || chr(10) ||
       'Келесі сайыстардың жаңалықтары мен фотосуреттері осы бөлімде жарияланады.',
       '/static/img/gallery/iqup-1.jpg',
       ARRAY['/static/img/gallery/iqup-2.jpg','/static/img/gallery/iqup-3.jpg','/static/img/gallery/iqup-4.jpg',
             '/static/img/gallery/iqup-5.jpg','/static/img/gallery/iqup-6.jpg','/static/img/gallery/iqup-7.jpg'],
       (SELECT id FROM events WHERE slug = 'qalalyq-intellektualdy-saiys')
WHERE NOT EXISTS (SELECT 1 FROM news);
