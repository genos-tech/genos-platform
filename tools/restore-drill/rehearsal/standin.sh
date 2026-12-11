#!/bin/bash
# Local stand-in for production, for rehearsing drill.sh on Linux:
#   standin.sh up <genos-api dir>   Postgres 18 "Postgres" + api "backend-django", demo workspace seeded
#   standin.sh down                 remove all of it
# Prints TASK_ID, NOTE_ID and the two-factor secret file for the driver.
set -eu
NET=drillsim
case "${1:-}" in
down)
    docker rm -f -v drillsim-api drillsim-pg drillsim-redis >/dev/null 2>&1 || true
    docker network rm $NET >/dev/null 2>&1 || true
    docker image rm drillsim-api >/dev/null 2>&1 || true
    exit 0 ;;
up) API_DIR="$2" ;;
*) echo "usage: standin.sh up <genos-api dir> | down"; exit 2 ;;
esac
HERE=$(cd "$(dirname "$0")" && pwd)
OUT="${STANDIN_OUT:-$HERE/.standin}"
mkdir -p "$OUT"
# Throwaway keys for the stand-in only.
key() { python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'; }
F=$(key); B=$(key)
printf '%s\n' "$F" > "$OUT/field"; printf '%s\n' "$B" > "$OUT/blind"
docker network create $NET >/dev/null
docker run -d --name drillsim-pg --network $NET -e POSTGRES_PASSWORD=standin -e POSTGRES_DB=railway \
    -e DATABASE_URL=postgresql://postgres:standin@localhost:5432/railway postgres:18 >/dev/null
docker run -d --name drillsim-redis --network $NET redis:7-alpine >/dev/null
git -C "$API_DIR" archive origin/main | docker build -q -t drillsim-api - >/dev/null
until docker exec drillsim-pg pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do sleep 1; done
docker run -d --name drillsim-api --network $NET -e PORT=8000 -e DJANGO_DEBUG=true -e ALLOWED_HOSTS=localhost \
    -e DATABASE_URL='postgresql://postgres:standin@drillsim-pg:5432/railway?sslmode=disable' \
    -e REDIS_URL=redis://drillsim-redis:6379/1 \
    -e DJANGO_MEDIA_ROOT=/app/backend_django/uploads -e RAILWAY_VOLUME_MOUNT_PATH=/app/backend_django/uploads \
    -e FIELD_ENCRYPTION_KEYS="$F" -e BLIND_INDEX_KEYS="$B" drillsim-api >/dev/null
docker exec drillsim-api python manage.py migrate -v 0
# genos-collab's table (not a Django model), as production has it.
docker exec drillsim-pg psql -q -U postgres -d railway -c \
    "create table if not exists yjs_documents (document_name text primary key, data bytea not null);
     insert into yjs_documents values ('note-1', 'standin'::bytea) on conflict do nothing;"
docker exec drillsim-api python manage.py create_reviewer_account --email drill-owner@example.test --apply --yes >/dev/null
docker cp "$HERE/seed.py" drillsim-api:/tmp/seed.py
docker exec drillsim-api sh -c 'python manage.py shell < /tmp/seed.py' | awk '/^IDS/ {print $2 > "'"$OUT/task"'"; print $3 > "'"$OUT/note"'"}'
docker cp drillsim-api:/tmp/totp_secret "$OUT/totp"
echo "stand-in up: task $(cat "$OUT/task"), note $(cat "$OUT/note")"
