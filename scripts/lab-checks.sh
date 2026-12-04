#!/bin/sh
# IQUP: Lab 10–14 тексерулері. Git Bash / WSL / Linux:  sh scripts/lab-checks.sh
# (Windows PowerShell-де командаларды жеке-жеке орындауға болады)
set -u
DC="docker compose"
PGU="${POSTGRES_USER:-appuser}"; PGD="${POSTGRES_DB:-projectdb}"

step() { printf '\n\033[1;34m== %s\033[0m\n' "$1"; }

step "Lab 10: сервистер күйі"
$DC ps

step "Lab 10: primary -> pg_is_in_recovery() = false"
$DC exec -T postgres_primary psql -U "$PGU" -d "$PGD" -Atc "SELECT pg_is_in_recovery();"
step "Lab 10: standby -> pg_is_in_recovery() = true"
$DC exec -T postgres_standby psql -U "$PGU" -d "$PGD" -Atc "SELECT pg_is_in_recovery();"
step "Lab 10: pg_stat_replication (state = streaming)"
$DC exec -T postgres_primary psql -U "$PGU" -d "$PGD" -c "SELECT client_addr, state, sync_state FROM pg_stat_replication;"
step "Lab 10: standby-ға жазу -> read-only қатесі күтіледі"
$DC exec -T postgres_standby psql -U "$PGU" -d "$PGD" -c "INSERT INTO venues(name,address,latitude,longitude) VALUES ('x','y',0,0);" 2>&1 | head -1

step "Lab 11: әр университеттің дербес схемасы"
$DC exec -T postgres_standby psql -U "$PGU" -d "$PGD" -c "\dn uni_*"

step "Lab 12: Nginx конфигурациясы"
$DC exec -T nginx nginx -t
step "Lab 12: HTTP -> HTTPS"
curl -sI http://lab.local | head -1
step "Lab 12: балансировка (/health x6, екі түрлі instance)"
for i in 1 2 3 4 5 6; do curl -sk https://lab.local/health; echo; done
step "Lab 12: static файлды Nginx береді"
curl -skI https://lab.local/static/css/iqup.css | grep -iE "^(HTTP|server|cache-control)"
step "Lab 12: тікелей 5000 порты жабық болуы керек"
curl -s -m 3 -o /dev/null -w "%{http_code}\n" http://localhost:5000/ || echo "қосылу мүмкін емес (дұрыс)"

step "Lab 14: қауіпсіздік тақырыптары"
curl -skI https://lab.local/ | grep -iE "^(strict|content-security|x-frame|x-content|referrer|permissions|cross-origin)"
step "Lab 14: 80 параллель сұраныс -> 429 жазбалары"
$DC exec -T nginx sh -c 'for i in $(seq 1 80); do wget -qO /dev/null http://127.0.0.1:8080/ & done; wait' 2>/dev/null
$DC logs nginx --since=1m | grep -c "status=429"

step "Lab 13: Quick Tunnel сілтемелері"
$DC logs cloudflared 2>&1 | grep -o "https://[a-z0-9-]*\.trycloudflare\.com" | tail -1
$DC logs cloudflared_admin 2>&1 | grep -o "https://[a-z0-9-]*\.trycloudflare\.com" | tail -1
