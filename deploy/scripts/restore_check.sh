#!/bin/sh
# Tiklash mashqi: oxirgi zaxirani ALOHIDA vaqtinchalik bazaga tiklab, ishlashini tekshiradi.
# Haqiqiy bazaga yozmaydi (faqat qatorlar sonini o'qiydi), vaqtinchalik baza oxirida o'chiriladi.
#   deploy/scripts/restore_check.sh [db_....dump]
#   Docker: docker compose exec backup sh /scripts/restore_check.sh
# PostgreSQL roli baza yarata olishi kerak:  sudo -u postgres psql -c "ALTER ROLE techservice CREATEDB;"
set -eu
umask 077

APP=${APP:-/srv/techservice/app}
PY=${PY:-/srv/techservice/venv/bin/python}
DEST=${BACKUP_DIR:-/srv/techservice/backups}
. "$(dirname "$0")/env.sh"
DATABASE_URL=${DATABASE_URL:-$(env_get DATABASE_URL "$APP/.env")}
fail() { echo "✗ $1" >&2; exit 1; }

DUMP=${1:-$(ls -1t "$DEST"/db_*.dump "$DEST"/db_*.sqlite3 2>/dev/null | head -n 1)}
[ -n "$DUMP" ] && [ -f "$DUMP" ] || fail "Zaxira topilmadi: $DEST"
echo "Zaxira: $DUMP"
[ -n "$(find "$DUMP" -mtime -2)" ] || echo "! Diqqat: bu nusxa 2 kundan eski — cron ishlayaptimi?"

TABLES='auth_user masters_master repair_service_servicerequest payments_payment payments_milestone'

case "$DUMP" in
*.dump)
    CHECK_DB="restore_check_$$"
    BASE=${DATABASE_URL%%\?*}; BASE=${BASE%/*}
    psql -qd "$DATABASE_URL" -c "CREATE DATABASE $CHECK_DB" || fail "Vaqtinchalik baza yaratilmadi (CREATEDB huquqi?)"
    trap 'psql -qd "$DATABASE_URL" -c "DROP DATABASE IF EXISTS $CHECK_DB"' EXIT
    pg_restore --no-owner --exit-on-error --dbname="$BASE/$CHECK_DB" "$DUMP" || fail 'pg_restore xato berdi'
    TARGET="$BASE/$CHECK_DB"
    count() { psql -Atd "$1" -c "SELECT count(*) FROM $2"; }
    LIVE=$DATABASE_URL
    ;;
*)
    WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
    cp "$DUMP" "$WORK/check.sqlite3"
    [ "$(sqlite3 "$WORK/check.sqlite3" 'PRAGMA integrity_check')" = ok ] || fail 'SQLite nusxasi buzuq'
    TARGET="$WORK/check.sqlite3"
    count() { sqlite3 "$1" "SELECT count(*) FROM $2"; }
    LIVE=${DATABASE_URL#sqlite://}; LIVE=${LIVE:-$APP/db.sqlite3}
    ;;
esac

printf '%-36s %10s %10s\n' 'Jadval' 'Zaxira' 'Hozir'
for table in $TABLES; do
    saved=$(count "$TARGET" "$table") || fail "$table o'qilmadi"
    printf '%-36s %10s %10s\n' "$table" "$saved" "$(count "$LIVE" "$table")"
done
[ "$(count "$TARGET" django_migrations)" -gt 0 ] || fail "Migratsiyalar jadvali bo'sh"

if [ -x "$PY" ]; then
    case "$TARGET" in postgres*) URL=$TARGET ;; *) URL="sqlite://$TARGET" ;; esac
    (cd "$APP" && DATABASE_URL="$URL" "$PY" manage.py check --database default >/dev/null) \
        || fail 'Ilova tiklangan baza bilan ishga tushmadi'
    echo '✓ Ilova tiklangan baza bilan ishga tushdi'
fi

FILES=$(ls -1t "$DEST"/files_*.tar.gz 2>/dev/null | head -n 1)
if [ -n "$FILES" ]; then
    echo "✓ Fayllar arxivi butun: $(tar -tzf "$FILES" | grep -vc '/$' || true) ta fayl ($FILES)"
else
    echo "! Fayllar arxivi yo'q (usta va ish rasmlari zaxiralanmagan)"
fi
echo '✓ Zaxiradan tiklash ishlaydi'
