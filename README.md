# IQUP — интеллектуалды сайыстың онлайн платформасы

IQUP — студенттерге арналған 5 кезеңдік интеллектуалды сайыстың веб-платформасы.
Қатысушы тіркеліп, онлайн ойнайды, деңгейін көтереді, университетінің рейтингіне ұпай қосады және
даулы сұраққа апелляция береді. Әкімші бөлек серверде сұрақтар базасын басқарады, өтінімдер мен
апелляцияларды қарайды және **оффлайн сайысты PDF-презентацияның орнына бір батырмамен экранға шығарады**.

| Сервер | Мекенжай | Міндеті |
|---|---|---|
| Пайдаланушы сайты | `https://lab.local` | тіркелу, ойын, рейтинг, апелляция, сайыстар, сауалнама, байланыс |
| Әкімші сервері | `https://admin.lab.local` | сұрақтар, өтінімдер, апелляциялар, университеттер, оффлайн экран, жоба паспорты |

---

## Мүмкіндіктер

**Қатысушы**
- Тіркелу / кіру (құпиясөз `werkzeug` хешімен сақталады). Сайтты барлығы шектеусіз қолданады.
- Университетті таңдау: ЕНУ, МНУ, ҚазАТЗУ, TAU Astana, AITU, AMU, AIU. Өтінімді **әкімші растайды**,
  расталғаннан кейін студенттің рейтингі университет есебіне қосылады.
- **Онлайн ойын — 5 кезең**: Жеңіл (тест), Аралас, Сынақ (ИКС/БҮЙТІП), Таным, Рас (бәс тігу: +2 / −1).
  Әр сұрақтың таймері: тест — **30 с**, ашық сұрақ — **1 мин**, соңғы кезең — **1,5 мин**.
  Уақыт серверде тексеріледі (`shown_at` + лимит), уақыт біткенде жауап автоматты жіберіледі.
  Әр кезеңнен кейін жауаптар көрсетіледі, соңында нәтиже шығады.
- **Деңгей көтеріп-түсіру**: 7 деңгей (Жас талапкер → Алаш зиялысы). Нәтиже 40%-дан жоғары болса рейтинг өседі,
  төмен болса азаяды. Ойын деңгейі (жеңіл ×0,6 / орташа ×1 / күрделі ×1,5) қатысушы өзі таңдайды.
- **Апелляция**: қате деп саналған әр сұраққа 7 күн ішінде. Әкімші қабылдаса, ұпай мен рейтинг қайта есептеледі.
- Ашық жауапты тексеру: баламалар (`Бейжің|Пекин`), регистр, тыныс белгілері, қ/к, ү/у ауыстыруы, ұсақ қателер.
- Университеттер мен қатысушылар рейтингі, сайыстар каталогы, сауалнама, карта бар байланыс беті.

**Әкімші (бөлек контейнер, бөлек домен, бөлек сессия cookie)**
- Сұрақтар базасы: CRUD, сурет/аудио жүктеу, JSON/CSV импорт, JSON экспорт, кезең бойынша сүзгі.
- Кезеңдер мен таймер баптаулары.
- Университет өтінімдерін растау/қабылдамау, апелляцияларды қарау.
- Университеттер: әрқайсысының **дербес деректер базасы** — PostgreSQL `uni_<код>` схемасы
  (`students`, `results`, `requests` көріністері, университет қосылғанда триггер арқылы автоматты жасалады), CSV экспорт.
- **Оффлайн сайыс режимі**: сұрақтарды базадан таңдау (немесе автоматты), командалар, 16:9 экран
  (мұқаба → Quiz туралы → командалар → кезең → сұрақтар → үзіліс → жауаптар → ұпай кестесі → қорытынды),
  таймер және дыбыс сигналы, телефоннан басқарылатын пульт, ұпай енгізу.
- Сайыстар каталогы, өткізу орындары (карта), сауалнама (сүзгі, жою, CSV), жоба паспорты (Lab 13), репликация күйі.

---

## Архитектура

```
                    https://lab.local        https://admin.lab.local
                            \                    /
   Cloudflare Quick Tunnel   \                  /
   (cloudflared :8080/:8081) ─► nginx:1.27 (TLS, static, rate limit, security headers)
                               /        \                 \
                         web:5000   web_replica:5000    admin:5001
                               \        |                 /
                    INSERT/UPDATE/DELETE ▼                ▼  SELECT (каталог, рейтинг, есептер)
                        postgres_primary ──WAL stream──► postgres_standby (hot standby, read only)
```

| Контейнер | Image | Порт |
|---|---|---|
| nginx | nginx:1.27-alpine | 80, 443 (жалғыз сыртқы порттар) |
| web, web_replica | iqup-app (Flask + gunicorn) | ішкі 5000 |
| admin | iqup-app | ішкі 5001 |
| postgres_primary | postgres:17-alpine | ішкі 5432 |
| postgres_standby | postgres:17-alpine | ішкі 5432 |
| cloudflared, cloudflared_admin | cloudflare/cloudflared | — |

Standby қолжетімсіз болса, оқулар уақытша primary-ден жүреді — бұл беттің төменгі жағында көрсетіледі
(«Деректер оқылды: standby / primary»).

---

## Іске қосу (Windows + Docker Desktop)

```powershell
git clone https://github.com/serikkaldan/iqup.git
cd iqup
copy .env.example .env        # .env ішіндегі құпиясөздерді өзгертіңіз
```

**1. Сертификат** (Git Bash немесе WSL):
```bash
sh nginx/gen-cert.sh          # nginx/certs/lab.local.crt + .key, SAN: lab.local, admin.lab.local
```

**2. hosts файлы** — `C:\Windows\System32\drivers\etc\hosts` (Блокнотты Administrator ретінде ашыңыз):
```
127.0.0.1  lab.local
127.0.0.1  admin.lab.local
```

**3. Іске қосу:**
```powershell
docker compose config
docker compose up -d --build
docker compose ps             # барлығы healthy болуы керек
```

**4. Ашу:** `https://lab.local` (қатысушы) және `https://admin.lab.local` (әкімші: `.env` ішіндегі
`ADMIN_EMAIL` / `ADMIN_PASSWORD`). Self-signed сертификат туралы ескертуде «Advanced → Proceed» басыңыз.

> **Ескі нұсқадан көшу.** Бұрынғы нұсқа `postgres:16` және `pg_primary_data` томдарын қолданған.
> Жаңа нұсқа PostgreSQL 17 және жаңа `pg17_*` томдарын қолданады, сондықтан база таза жасалып, 86 сұрақ
> автоматты жүктеледі. Алдымен ескі контейнерлерді тоқтатыңыз: `docker compose down --remove-orphans`.

---

## Оффлайн сайысты экранға шығару

1. `admin.lab.local` → **Оффлайн сайыс (экран)** → «Жаңа сайыс» (сұрақтар әр кезеңге автоматты таңдалады).
2. Сұрақтарды тексеріңіз/ауыстырыңыз, командаларды қосыңыз.
3. **Экран ↗** — проектор тұрған компьютерде ашып, `F` (толық экран) басыңыз.
4. Басқару: `→`/`Space` келесі, `←` артқа, `T` таймер, `R` таймерді қайта бастау, `B` экранды қарайту.
   Немесе телефоннан **Пульт** бетін ашыңыз — экран мен пульт сервер арқылы синхрондалады.
5. Кезең соңында **Пульт → Командалар ұпайы** бөліміне ұпайларды енгізіңіз — экрандағы кесте өзі жаңарады.

Аудио/видео сұрақтар (әнді, күйді, дауысты табу) базада «тек оффлайн» режимімен бар — файлын
сұрақты өңдеу бетінде жүктеңіз.

## Сұрақтар базасы

`data/questions.json` — 4 презентациядан (IQUP 22.01, ASK camp, IQAS, Teztap) жиналған 86 сұрақ,
дұрыс жауаптар жауап слайдтарынан алынды. Жаңа сұрақтарды әкімші панелінен қосуға немесе
JSON/CSV арқылы импорттауға болады. `db/primary-init/03-seed.sql` осы файлдан жасалады:
```bash
python3 scripts/build_seed.py
```

---

## Зертханалық жұмыстарды тексеру

Барлық тексеру бір скриптте: `sh scripts/lab-checks.sh`. Әкімші панеліндегі **Репликация күйі** беті де
`pg_is_in_recovery()` және `pg_stat_replication` нәтижесін көрсетеді.

| Lab | Талап | Қайда |
|---|---|---|
| 10 | web + primary + standby, жазу primary-ге, оқу standby-дан, қай серверден оқылғаны көрінеді | `compose.yml`, `app/iqup_common/db.py`, бет футері |
| 10 | Ақау сынағы: `docker compose stop postgres_standby` → сайт жұмыс істейді → `start` → синхрондалады | төменде |
| 11 | users / products(=`events`) / survey_responses / offices(=`venues`), рөлдер, /admin қорғауы, CSRF, HttpOnly cookie | `db/primary-init/02-schema.sql` |
| 12 | Nginx, екі web данасы, HTTPS, `lab.local`, static, health, failover | `nginx/nginx.conf` |
| 13 | `/project` жоба паспорты, Cloudflare Quick Tunnel | әкімші → Жоба паспорты, `cloudflared` |
| 14 | Security headers, rate/connection limit, 429 | `nginx/security_headers.conf` |

```powershell
# Lab 10: репликация ақауы
docker compose stop postgres_standby
#   -> сайтта жаңа жазба қосыңыз (мысалы, сауалнама), бет төменінде «primary (standby қолжетімсіз)»
docker compose start postgres_standby
docker compose exec postgres_primary psql -U appuser -d projectdb -c "SELECT client_addr,state,sync_state FROM pg_stat_replication;"

# Lab 12: web ақауы
docker compose stop web
curl -k https://lab.local/health        # instance = web_replica
docker compose start web

# Lab 13: туннель сілтемелері
docker compose logs cloudflared --tail=50        # https://....trycloudflare.com -> пайдаланушы сайты
docker compose logs cloudflared_admin --tail=50  # әкімші сервері

# Lab 14: 429 тексеру
docker compose exec nginx sh -c 'for i in $(seq 1 80); do wget -qO /dev/null http://127.0.0.1:8080/ & done; wait'
docker compose logs nginx --since=2m | Select-String "status=429"
```

---

## Жоба құрылымы

```
compose.yml               барлық сервистер
Dockerfile                web / web_replica / admin үшін бір image
app/
  iqup_common/            db (primary/standby), security (CSRF, cookie), scoring (жауап, рейтинг, деңгей)
  user_app/               пайдаланушы сайты + game.py (ойын қозғалтқышы)
  admin_app/              әкімші сервері: content.py (база), live.py (оффлайн экран)
  wsgi_user.py, wsgi_admin.py
static/                   css, js, қаріптер (Onest, қазақ әріптері), лого, ою-өрнек SVG, промо-видео, фотолар
db/primary-init/          01-replication.sh, 02-schema.sql, 03-seed.sql
db/standby/               setup-standby.sh (pg_basebackup + hot_standby)
nginx/                    nginx.conf, security_headers.conf, proxy_params.conf, gen-cert.sh
data/questions.json       сұрақтар базасы
scripts/                  build_seed.py, lab-checks.sh
```

## Қауіпсіздік

- Барлық SQL сұраулары параметрленген (`%s`); құпиясөздер тек хеш түрінде.
- Өзгеріс енгізетін барлық формаларда және JSON API-да CSRF токені.
- Сессия cookie: `HttpOnly`, `Secure`, `SameSite=Lax`; пайдаланушы мен әкімшінің cookie-лері бөлек.
- Әкімші рөлі әр сұраныста серверде (primary) тексеріледі; рөл тіркелу формасынан қабылданбайды.
- CSP `style-src 'self'`: inline стиль/скрипт жоқ, қаріптер мен медиа өз серверден.
- `.env`, `nginx/certs/*.key` репозиторийге жіберілмейді.
