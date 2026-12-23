#!/bin/sh
# Kunlik zaxira nusxa: ma'lumotlar bazasi + yuklangan fayllar. Har nusxa o'sha zahoti o'qib tekshiriladi.
#   cron: 30 3 * * *  /srv/techservice/app/deploy/scripts/backup.sh
#   Docker: docker-compose.yml dagi «backup» xizmati shu skriptni o'zi ishga tushiradi
# Tiklab ko'rish: deploy/scripts/restore_check.sh (oyiga bir marta)
set -eu
umask 077   # zaxirada shaxsiy ma'lumotlar bor — faqat egasi o'qiydi

APP=${APP:-/srv/techservice/app}
FILES_DIR=${FILES_DIR:-/srv/techservice}       # ichida media/ va private_media/
DEST=${BACKUP_DIR:-/srv/techservice/backups}
KEEP_DAYS=${BACKUP_KEEP_DAYS:-14}
STAMP=$(date +%Y-%m-%d_%H%M)
. "$(dirname "$0")/env.sh"
DATABASE_URL=${DATABASE_URL:-$(env_get DATABASE_URL "$APP/.env")}

mkdir -p "$DEST"
# Avval .part — uzilib qolgan nusxa tayyor zaxiraga o'xshab turmasin
trap 'rm -f "$DEST"/*.part' EXIT

case "$DATABASE_URL" in
postgres*)
    DB="$DEST/db_$STAMP.dump"
    pg_dump --format=custom --no-owner --dbname="$DATABASE_URL" --file="$DB.part"
    pg_restore --list "$DB.part" | grep -q 'TABLE DATA public django_migrations' \
        || { echo "XATO: nusxada jadvallar yo'q" >&2; exit 1; }
    ;;
*)
    DB="$DEST/db_$STAMP.sqlite3"
    SQLITE=${DATABASE_URL#sqlite://}
    sqlite3 "${SQLITE:-$APP/db.sqlite3}" ".backup '$DB.part'"
    [ "$(sqlite3 "$DB.part" 'PRAGMA integrity_check')" = ok ] || { echo 'XATO: SQLite nusxasi buzuq' >&2; exit 1; }
    ;;
esac
mv "$DB.part" "$DB"

FILES=''
for name in media private_media; do
    [ -d "$FILES_DIR/$name" ] && FILES="$FILES $name"
done
if [ -n "$FILES" ]; then
    ARCHIVE="$DEST/files_$STAMP.tar.gz"
    # shellcheck disable=SC2086
    tar -czf "$ARCHIVE.part" -C "$FILES_DIR" $FILES
    tar -tzf "$ARCHIVE.part" >/dev/null
    mv "$ARCHIVE.part" "$ARCHIVE"
else
    echo "Ogohlantirish: $FILES_DIR ichida media/ ham, private_media/ ham yo'q — rasmlar zaxiralanmadi" >&2
fi

# Eski nusxalar faqat yangisi muvaffaqiyatli bo'lgandan keyin o'chiriladi
find "$DEST" -type f -name 'db_*' -mtime +"$KEEP_DAYS" -exec rm -f {} +
find "$DEST" -type f -name 'files_*' -mtime +"$KEEP_DAYS" -exec rm -f {} +

# Server bilan birga yo'qolmasligi uchun boshqa joyga nusxalang (masalan rclone bilan):
# rclone copy "$DEST" remote:techservice-backups --max-age 25h
echo "Zaxira tayyor: $(ls -1 "$DEST" | grep "$STAMP" | tr '\n' ' ')"
