-- Университеттердің ресми логотиптері және AMU-дың жаңа атауы
ALTER TABLE universities ADD COLUMN IF NOT EXISTS logo_wide_url VARCHAR(300);
UPDATE universities u SET logo_url = '/static/img/uni/' || u.code || '.png',
       logo_wide_url = '/static/img/uni/' || u.code || '-full.png'
 WHERE u.code IN ('enu','mnu','kazatu','tau','aitu','amu','aiu') AND u.logo_url IS NULL;
UPDATE universities SET full_name = 'Төрегелді Шарманов атындағы Ұлттық медицина университеті'
 WHERE code = 'amu' AND full_name = 'Астана медицина университеті';
UPDATE universities SET description = 'Төрегелді Шарманов атындағы Ұлттық медицина университеті (бұрынғы Астана медицина университеті) — дәрігерлер, фармацевтер және қоғамдық денсаулық сақтау мамандарын даярлайтын медициналық университет.'
 WHERE code = 'amu' AND description LIKE 'Астана медицина университеті —%';
