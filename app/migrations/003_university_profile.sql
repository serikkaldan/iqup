-- Университет беті: сипаттама, құрылған жылы, сайт, логотип
ALTER TABLE universities ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE universities ADD COLUMN IF NOT EXISTS founded     SMALLINT CHECK (founded BETWEEN 1800 AND 2100);
ALTER TABLE universities ADD COLUMN IF NOT EXISTS website     VARCHAR(200);
ALTER TABLE universities ADD COLUMN IF NOT EXISTS logo_url    VARCHAR(300);
UPDATE universities SET founded = 1996, website = 'https://enu.kz',
  description = 'Л.Н. Гумилев атындағы Еуразия ұлттық университеті — Астанадағы ең ірі көпсалалы ұлттық университеттердің бірі. Жаратылыстану, гуманитарлық, техникалық және халықаралық бағыттар бойынша мамандар даярлайды.'
  WHERE code = 'enu' AND description IS NULL;
UPDATE universities SET founded = 1994, website = 'https://mnu.kz',
  description = 'Maqsut Narikbayev University (бұрынғы ҚазГЗУ) — құқық, бизнес, қаржы және гуманитарлық ғылымдар бағытындағы университет.'
  WHERE code = 'mnu' AND description IS NULL;
UPDATE universities SET founded = 1957, website = 'https://kazatu.edu.kz',
  description = 'С. Сейфуллин атындағы Қазақ агротехникалық зерттеу университеті — аграрлық ғылым, ветеринария, инженерия және ақпараттық технологиялар бағытындағы зерттеу университеті.'
  WHERE code = 'kazatu' AND description IS NULL;
UPDATE universities SET
  description = 'TAU Astana — Астанадағы көпсалалы университет: экономика, құқық, ақпараттық технологиялар және гуманитарлық бағыттар.'
  WHERE code = 'tau' AND description IS NULL;
UPDATE universities SET founded = 2019, website = 'https://astanait.edu.kz',
  description = 'Astana IT University — ақпараттық технологиялар, киберқауіпсіздік, деректер ғылымы және цифрлық медиа бойынша мамандар даярлайтын университет.'
  WHERE code = 'aitu' AND description IS NULL;
UPDATE universities SET founded = 1964, website = 'https://amu.edu.kz',
  description = 'Астана медицина университеті — дәрігерлер, фармацевтер және қоғамдық денсаулық сақтау мамандарын даярлайтын медициналық университет.'
  WHERE code = 'amu' AND description IS NULL;
UPDATE universities SET
  description = 'Астана халықаралық университеті — халықаралық қатынастар, құқық, педагогика, экономика және IT бағыттары бар көпсалалы университет.'
  WHERE code = 'aiu' AND description IS NULL;
