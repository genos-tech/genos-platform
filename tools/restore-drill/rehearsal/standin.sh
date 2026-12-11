#!/bin/bash
# Local stand-in for production, for rehearsing drill.sh on Linux:
#   standin.sh up <genos-api dir>   Postgres 18 "Postgres" + api "backend-django", demo workspace seeded
#   standin.sh hooks                fault switches for the rehearsal scenarios (run after up)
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
hooks)
    # Wrappers in /usr/local/bin (first on PATH) around the server commands
    # drill.sh runs. Each does nothing unless its switch file exists:
    #   /tmp/drill-noise     error text on stderr, and 4 s slower (time to press keys)
    #   /tmp/drill-stuck     pg_dump first waits an hour in a genos-drill session
    #   /tmp/drill-truncate  sha256sum drops its last line
    docker exec -i drillsim-pg sh -c 'cat > /usr/local/bin/pg_dump && chmod 755 /usr/local/bin/pg_dump' <<'W'
#!/bin/sh
if [ -e /tmp/drill-noise ]; then echo "pg_dump: warning: stand-in error text on stderr" >&2; sleep 4; fi
[ -e /tmp/drill-stuck ] && psql "$1" -Xqc 'select pg_sleep(3600)' >/dev/null 2>&1
exec /usr/lib/postgresql/18/bin/pg_dump "$@"
W
    for prog in tar sha256sum; do
        real=$(docker exec drillsim-api sh -c "PATH=/usr/bin:/bin command -v $prog")
        docker exec -i drillsim-api sh -c "cat > /usr/local/bin/$prog && chmod 755 /usr/local/bin/$prog" <<W
#!/bin/sh
if [ -e /tmp/drill-noise ]; then echo "$prog: stand-in error text on stderr" >&2; sleep 4; fi
if [ "$prog" = sha256sum ] && [ -e /tmp/drill-truncate ]; then $real "\$@" | sed '\$d'; exit 0; fi
exec $real "\$@"
W
    done
    # A few more uploads (files only, no rows), so a cut-short list shows.
    docker exec drillsim-api sh -c 'for i in 1 2 3 4; do echo "extra upload $i" > "$DJANGO_MEDIA_ROOT/extra-$i.txt"; done'
    echo "hooks installed"
    exit 0 ;;
up) API_DIR="$2" ;;
*) echo "usage: standin.sh up <genos-api dir> | hooks | down"; exit 2 ;;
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
