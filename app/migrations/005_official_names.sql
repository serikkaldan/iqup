-- Университеттердің ресми атаулары мен сайттары
UPDATE universities SET full_name = 'Тұран-Астана университеті', short_name = 'TAU', founded = COALESCE(founded, 1998),
       website = COALESCE(website, 'https://tau-edu.kz') WHERE code = 'tau';
UPDATE universities SET website = COALESCE(website, 'https://aiu.kz') WHERE code = 'aiu';
UPDATE universities SET description = 'Тұран-Астана университеті — 1998 жылы құрылған жеке университет: гуманитарлық-экономикалық бағыттар, дизайн, қызмет көрсету және туризм.'
       WHERE code = 'tau' AND description LIKE 'TAU Astana —%';
