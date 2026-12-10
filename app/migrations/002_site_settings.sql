-- Сайт баптаулары (мысалы, ойын музыкасы)
CREATE TABLE IF NOT EXISTS site_settings (
    key         VARCHAR(60) PRIMARY KEY,
    value       TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO site_settings (key, value) VALUES ('game_music_url', NULL), ('game_music_enabled', '1')
ON CONFLICT (key) DO NOTHING;
