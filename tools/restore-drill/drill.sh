#!/bin/bash
# Genos restore drill: one script for genos-docs operations/RESTORE_DRILL_CHECKLIST.md
# (MIP-2248). Run it on the Mac, in Terminal:
#
#   bash drill.sh --check     # today: is everything ready? Reads no production data.
#   bash drill.sh             # the drill itself (about 40 minutes)
#
# What it does: copies production's database and uploads (read-only), restores
# them into throwaway containers on this Mac, checks counts, sign-in, a task, a
# note, the files and the erasure replay, prints the figures, and deletes
# everything it made. It never restores anything onto Railway.
#
# Written for macOS /bin/bash 3.2: no associative arrays, no ${x,,}, no heredoc
# inside $(...). Keep it that way.

# shellcheck disable=SC2088  # "~/genos-drill.noindex" in messages is text for Ken, not a path
set -u
set -o pipefail
umask 077

# ----------------------------------------------------------------- settings --
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
DRILL_DIR="$HOME/genos-drill.noindex"   # .noindex: Spotlight does not index it
API_DIR="${GENOS_API_DIR:-$SCRIPT_DIR/../../../genos-api}"
PROJECT_NAME="${DRILL_PROJECT:-genos}"
ENV_NAME="production"
SVC_PG="Postgres"
SVC_API="backend-django"
NET="genos-drill"
C_PG="genos-drill-pg"
C_REDIS="genos-drill-redis"
C_API="genos-drill-api"
VOL_PG="genos-drill-pgdata"
VOL_MEDIA="genos-drill-media"
IMG_API="genos-drill-api"
TASK_ID="${DRILL_TASK_ID:-3340}"   # MIP-2248 itself
NOTE_ID="${DRILL_NOTE_ID:-319}"    # a task note ("Findings: security ...")
# Test switch: lets the rehearsal run on Linux. Never set it on the Mac.
TEST_ON_LINUX="${DRILL_TEST_ON_LINUX:-0}"

MODE="run"
NO_PASSWORD=0
for arg in "$@"; do
    case "$arg" in
        --check) MODE="check" ;;
        --no-password) NO_PASSWORD=1 ;;
        -h|--help)
            sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
            echo
            echo "Options:"
            echo "  --check         only check that everything is ready (no production data)"
            echo "  --no-password   you sign in to Genos only with Google or GitHub: the drill"
            echo "                  sets a drill-only password on the COPY (never on production)"
            exit 0 ;;
        *) echo "Unknown option: $arg (try --help)"; exit 2 ;;
    esac
done

# ------------------------------------------------------------------ output --
if [ -t 1 ]; then
    GREEN=$(printf '\033[32m'); RED=$(printf '\033[31m'); YELLOW=$(printf '\033[33m')
    BOLD=$(printf '\033[1m'); OFF=$(printf '\033[0m')
else
    GREEN=""; RED=""; YELLOW=""; BOLD=""; OFF=""
fi

STEP_NO=0
CURRENT_STEP="starting"
FAILS=0

section() {
    STEP_NO=$((STEP_NO + 1))
    CURRENT_STEP="$1"
    echo
    echo "${BOLD}==== Step $STEP_NO: $1 ====${OFF}"
}
say()  { echo "$*" | fold -s -w 78; }
pass() { echo "${GREEN}PASS${OFF}  $*"; }
warn() { echo "${YELLOW}NOTE${OFF}  $*"; }
bad()  { echo "${RED}FAIL${OFF}  $*"; FAILS=$((FAILS + 1)); }
todo() { echo "      What to do: $*" | fold -s -w 78 | sed '2,$s/^/      /'; }

# Stop the drill: say what failed and what to do. The exit trap cleans up.
die() {
    bad "$1"
    [ -n "${2:-}" ] && todo "$2"
    RESULT="FAIL at '$CURRENT_STEP': $1"
    exit 1
}

now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }
now_s()   { date -u +%s; }
dur() {   # seconds -> "4m 07s"
    local s="$1"
    printf '%dm %02ds' $((s / 60)) $((s % 60))
}
human() { # bytes -> "1.2 GB"
    awk -v b="$1" 'BEGIN {
        split("B KB MB GB TB", u, " "); i = 1
        while (b >= 1024 && i < 5) { b /= 1024; i++ }
        printf (i == 1 ? "%d %s" : "%.1f %s"), b, u[i] }'
}
bytes_of() { wc -c < "$1" | tr -d ' '; }

# Railway, always pinned to the production environment, read-only commands only.
# Runs from the genos-api folder, where the CLI is linked: the CLI finds the
# linked project from the current folder, and the drill works in another one.
rw_ssh() {
    local svc="$1"; shift
    (cd "$API_DIR" && railway ssh --service "$svc" --environment "$ENV_NAME" "$@")
}

# ----------------------------------------------------- results for the end --
RESULT=""
PG_VERSION_NUM=""
PG_IMAGE=""
RPO_PG=""
RPO_MEDIA=""
SIZE_DUMP=""
SIZE_DB=""
SIZE_MEDIA=""
N_FILES=""
T_COPY_TAKEN=""
T_COPY_DELETED=""
DUMP_SECS=""
MEDIA_SECS=""
RTO_SECS=""
COUNTS_RESULT="not reached"
VERIFY_RESULT="not reached"
FILES_RESULT="not reached"
MEDIA_CHECK_RESULT="not reached"
ERASURE_RESULT="not reached"
MIGRATE_RESULT="not reached"
CLEANUP_RESULT="not reached"
API_SHA=""
STARTED=0
REPORT=0
CAFF_PID=""

# ----------------------------------------------------------------- cleanup --
cleanup() {
    [ "$STARTED" = 1 ] || return 0
    STARTED=0
    echo
    echo "${BOLD}==== Clean-up (runs every time, also after a failure or Ctrl-C) ====${OFF}"
    unset FIELD_ENCRYPTION_KEYS BLIND_INDEX_KEYS Q DRILL_PW
    docker rm -f -v "$C_API" "$C_PG" "$C_REDIS" >/dev/null 2>&1
    docker volume rm "$VOL_PG" "$VOL_MEDIA" >/dev/null 2>&1
    docker network rm "$NET" >/dev/null 2>&1
    docker image rm "$IMG_API" >/dev/null 2>&1
    cd "$HOME" || cd /
    if [ "$TEST_ON_LINUX" != 1 ]; then
        tmutil removeexclusion "$DRILL_DIR" >/dev/null 2>&1
    fi
    case "$DRILL_DIR" in
        */genos-drill.noindex) rm -rf "$DRILL_DIR" ;;
    esac
    [ -n "$CAFF_PID" ] && kill "$CAFF_PID" >/dev/null 2>&1
    T_COPY_DELETED=$(now_iso)

    local left=""
    [ -n "$(docker ps -aq --filter name=genos-drill)" ] && left="$left containers"
    docker volume inspect "$VOL_PG" >/dev/null 2>&1 && left="$left volume"
    docker volume inspect "$VOL_MEDIA" >/dev/null 2>&1 && left="$left media-volume"
    docker network inspect "$NET" >/dev/null 2>&1 && left="$left network"
    docker image inspect "$IMG_API" >/dev/null 2>&1 && left="$left image"
    [ -e "$DRILL_DIR" ] && left="$left folder(~/genos-drill.noindex)"
    if [ -z "$left" ]; then
        CLEANUP_RESULT="nothing left (containers, volumes, network, image, ~/genos-drill.noindex, keys)"
        pass "Clean-up: $CLEANUP_RESULT."
    else
        CLEANUP_RESULT="LEFT OVER:$left"
        bad "Clean-up left something behind:$left"
        todo "copy this whole screen to the master. To remove it by hand: docker rm -f -v $C_API $C_PG $C_REDIS; docker volume rm $VOL_PG $VOL_MEDIA; docker network rm $NET; docker image rm $IMG_API; rm -rf ~/genos-drill.noindex"
    fi
}

report() {
    [ "$REPORT" = 1 ] || return 0
    [ -n "$RESULT" ] || RESULT="stopped at '$CURRENT_STEP'"
    echo
    echo "${BOLD}==== Copy everything between the two lines to the master ====${OFF}"
    echo "------------------------------------------------------------------"
    echo "Restore drill (MIP-2248), drill.sh ${API_SHA:+api main $API_SHA}"
    echo "Date:                $(date -u +%Y-%m-%d)"
    echo "Result:              $RESULT"
    echo "Postgres version:    ${PG_VERSION_NUM:-?} (image ${PG_IMAGE:-?})"
    echo "RPO (newest Railway backup): Postgres: ${RPO_PG:-?} | uploads: ${RPO_MEDIA:-?}"
    echo "RTO (restore start to verified): ${RTO_SECS:+$(dur "$RTO_SECS")}"
    echo "Sizes:               dump ${SIZE_DUMP:-?} | restored database ${SIZE_DB:-?} | uploads copy ${SIZE_MEDIA:-?} (${N_FILES:-?} files)"
    echo "Copy times:          dump ${DUMP_SECS:+$(dur "$DUMP_SECS")} | uploads ${MEDIA_SECS:+$(dur "$MEDIA_SECS")}"
    echo "Counts:              $COUNTS_RESULT"
    echo "Migrations:          $MIGRATE_RESULT"
    echo "Sign-in/task/note/file: $VERIFY_RESULT"
    echo "Files:               $FILES_RESULT"
    echo "media_check:         $MEDIA_CHECK_RESULT"
    echo "Erasure replay:      $ERASURE_RESULT"
    echo "Copy taken (UTC):    ${T_COPY_TAKEN:-not taken}"
    echo "Copy deleted (UTC):  ${T_COPY_DELETED:-?}"
    echo "Clean-up:            $CLEANUP_RESULT"
    echo "Keyrings came from:  (write: offline copy, or Railway dashboard)"
    echo "------------------------------------------------------------------"
    echo
    say "Last, in the Railway dashboard (look only): no staged change waits on the project canvas; Postgres has no TCP proxy; the backup schedules are still on."
}

on_exit() {
    local code=$?
    trap '' INT TERM HUP
    [ -t 0 ] && stty echo 2>/dev/null
    cleanup
    report
    exit "$code"
}
on_signal() {
    RESULT="STOPPED by Ctrl-C (or the window closed) during '$CURRENT_STEP'"
    echo
    warn "Stopped. Cleaning up now; wait for the 'Clean-up' line."
    exit 130
}
trap on_exit EXIT
trap on_signal INT TERM HUP

# ------------------------------------------------------------- preflight --
preflight() {
    local ok=1

    section "Is this Mac ready?"
    say "Checking the computer, Docker, the Railway login and the genos-api code. Nothing here reads production data."

    case "$(uname -s)" in
        Darwin) pass "This is a Mac." ;;
        *)  if [ "$TEST_ON_LINUX" = 1 ]; then
                warn "Not a Mac: running under the rehearsal test switch."
            else
                echo "${RED}FAIL${OFF}  Run this on the Mac, not on $(uname -s). The copy holds every customer's data, and agents work on the Ubuntu machine."
                exit 2
            fi ;;
    esac

    local c missing=""
    for c in docker git railway base64 tar awk; do
        command -v "$c" >/dev/null 2>&1 || missing="$missing $c"
    done
    if [ -n "$missing" ]; then
        bad "Missing programs:$missing"
        todo "install them (Docker Desktop from docker.com; Railway CLI: brew install railway), then run: bash drill.sh --check"
        return 1
    fi
    pass "docker, git, railway, base64, tar and awk are installed."

    if docker info >/dev/null 2>&1; then
        pass "Docker is running."
    else
        bad "Docker is not running."
        todo "open the Docker Desktop app, wait until its whale icon stops moving, then run: bash drill.sh --check"
        return 1
    fi

    if [ "$TEST_ON_LINUX" = 1 ]; then
        warn "FileVault check skipped (rehearsal on Linux)."
    elif fdesetup status 2>/dev/null | grep -q "FileVault is On"; then
        pass "FileVault (disk encryption) is on."
    else
        bad "FileVault is not on. The copy must only sit on an encrypted disk."
        todo "System Settings > Privacy & Security > FileVault > Turn On. Wait until it finishes, then run: bash drill.sh --check"
        ok=0
    fi

    # Decoding test: the copy travels as base64 text. Make sure this Mac
    # decodes it exactly (Linux-style 76-column lines, Windows-style line ends).
    local n
    n=$(printf '%s\r\n' \
        'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8gISIjJCUmJygpKissLS4vMDEyMzQ1Njc4' \
        'OTo7PD0+P0BBQkNERUZHSElKS0xNTk9QUVJTVFVWV1hZWltcXV5fYGFiY2RlZmdoaWprbG1ub3Bx' \
        'cnN0dXZ3eHl6e3x9fn+AgYKDhIWGh4iJiouMjY6PkJGSk5SVlpeYmZqbnJ2en6ChoqOkpaanqKmq' \
        'q6ytrq+wsbKztLW2t7i5uru8vb6/wMHCw8TFxsfIycrLzM3Oz9DR0tPU1dbX2Nna29zd3t/g4eLj' \
        '5OXm5+jp6uvs7e7v8PHy8/T19vf4+fr7/P3+/w==' \
        | tr -d '\r' | base64 -d 2>/dev/null | cksum | awk '{print $1 " " $2}')
    if [ "$n" = "1313719201 256" ]; then
        pass "This Mac decodes the copy format exactly (all 256 byte values)."
    else
        bad "base64 decoding test gave '$n' instead of '1313719201 256'."
        todo "copy this screen to the master; the copy commands need a change for this Mac."
        ok=0
    fi

    # genos-api checkout: the api image is built from origin/main.
    if [ -d "$API_DIR/.git" ] || git -C "$API_DIR" rev-parse --git-dir >/dev/null 2>&1; then
        API_DIR=$(cd "$API_DIR" && pwd)
        if git -C "$API_DIR" remote get-url origin 2>/dev/null | grep -q "genos-api"; then
            pass "genos-api code found at $API_DIR"
        else
            bad "$API_DIR is not a genos-api checkout."
            todo "run with GENOS_API_DIR set, for example: GENOS_API_DIR=~/git/genos-split/genos-api bash drill.sh --check"
            ok=0
        fi
    else
        bad "No genos-api checkout at $API_DIR"
        todo "run with GENOS_API_DIR set, for example: GENOS_API_DIR=~/git/genos-split/genos-api bash drill.sh --check"
        ok=0
    fi

    section "Is the Railway command line logged in and pointed at production?"
    if railway whoami >/dev/null 2>&1; then
        pass "Railway: logged in."
    else
        bad "Railway: not logged in."
        todo "type: railway login   (a browser opens; approve it), then run: bash drill.sh --check"
        return 1
    fi
    local status proj envn
    status=$(cd "$API_DIR" 2>/dev/null && railway status 2>/dev/null)
    proj=$(printf '%s\n' "$status" | awk -F': *' '/^Project:/ {print $2; exit}' | tr -d ' \r')
    envn=$(printf '%s\n' "$status" | awk -F': *' '/^Environment:/ {print $2; exit}' | tr -d ' \r')
    if [ "$proj" = "$PROJECT_NAME" ] && [ "$envn" = "$ENV_NAME" ]; then
        pass "Railway: linked to project '$proj', environment '$envn'."
    else
        bad "Railway: linked to project '${proj:-none}', environment '${envn:-none}' (needed: '$PROJECT_NAME', '$ENV_NAME')."
        todo "type: cd $API_DIR && railway link   then pick the workspace, project '$PROJECT_NAME' and environment '$ENV_NAME' with the arrow keys and Enter. Then run: bash drill.sh --check"
        return 1
    fi
    # Every railway command below runs from the genos-api folder, where it is linked.
    cd "$API_DIR" || return 1

    section "Can this Mac reach the Postgres and backend-django services?"
    say "This asks Postgres only for its version number and size, and backend-django only for the size of the uploads folder. No rows, no file contents."
    local out
    out=$(rw_ssh "$SVC_PG" 'PGOPTIONS='"'"'-c default_transaction_read_only=on'"'"' psql "$DATABASE_URL" -X -P pager=off -Atc "select current_setting('"'"'server_version_num'"'"') || '"'"' '"'"' || pg_database_size(current_database())"' 2>&1 | tr -d '\r')
    PG_VERSION_NUM=$(printf '%s\n' "$out" | awk '/^[0-9]+ [0-9]+$/ {print $1; exit}')
    DB_BYTES=$(printf '%s\n' "$out" | awk '/^[0-9]+ [0-9]+$/ {print $2; exit}')
    if [ -n "$PG_VERSION_NUM" ]; then
        local major=$((PG_VERSION_NUM / 10000))
        PG_IMAGE="postgres:$major"
        pass "Postgres answers: version $PG_VERSION_NUM (major $major), database $(human "$DB_BYTES")."
        [ "$major" = 18 ] || warn "Production is not on Postgres 18 but $major: the drill uses $PG_IMAGE. Tell the master (BACKUP_RESTORE.md section 6 records 18)."
    else
        bad "Could not reach the Postgres service with 'railway ssh'."
        echo "      It said: $(printf '%s' "$out" | head -n 3 | cut -c1-200)"
        todo "type: railway ssh keys add   (accept the default key), then run: bash drill.sh --check. If it still fails, tell the master: the fallback is BACKUP_RESTORE.md section 2.2 (TCP proxy on, dump, proxy off)."
        return 1
    fi

    # The copy travels through exactly this pipe. A banner or stray text from
    # 'railway ssh' would corrupt it: send a known word through it first.
    out=$(rw_ssh "$SVC_PG" 'printf genos-drill-probe | base64' 2>/dev/null | tr -d '\r' | base64 -d 2>/dev/null)
    if [ "$out" = "genos-drill-probe" ]; then
        pass "The copy pipe through 'railway ssh' is clean."
    else
        bad "Text sent through 'railway ssh' came back changed: the copy would be corrupted."
        todo "copy this screen to the master. The fallback is BACKUP_RESTORE.md section 2.2 (TCP proxy on, dump, proxy off)."
        return 1
    fi

    out=$(rw_ssh "$SVC_API" 'd="${DJANGO_MEDIA_ROOT:-$RAILWAY_VOLUME_MOUNT_PATH}"; test -n "$d" && test -d "$d" && echo "uploads-kb $(du -sk "$d" | cut -f1)"' 2>&1 | tr -d '\r')
    MEDIA_KB=$(printf '%s\n' "$out" | awk '/^uploads-kb [0-9]+$/ {print $2; exit}')
    if [ -n "$MEDIA_KB" ]; then
        pass "backend-django answers: uploads folder $(human $((MEDIA_KB * 1024)))."
    else
        bad "Could not reach backend-django with 'railway ssh', or it has no uploads folder."
        echo "      It said: $(printf '%s' "$out" | head -n 3 | cut -c1-200)"
        todo "type: railway ssh keys add, then run: bash drill.sh --check. If it still fails, copy this screen to the master."
        return 1
    fi

    section "Is there enough free disk space?"
    # Home disk: the dump (at most the database size), the uploads archive and
    # its unpacked copy, plus 2 GB to spare.
    local need_home=$(( DB_BYTES / 1024 + 2 * MEDIA_KB + 2 * 1024 * 1024 ))
    local free_home
    free_home=$(df -Pk "$HOME" | awk 'NR == 2 {print $4}')
    if [ "$free_home" -ge "$need_home" ]; then
        pass "Mac disk: $(human $((free_home * 1024))) free, about $(human $((need_home * 1024))) needed."
    else
        bad "Mac disk: $(human $((free_home * 1024))) free, about $(human $((need_home * 1024))) needed."
        todo "empty the Trash or delete large files, then run: bash drill.sh --check"
        ok=0
    fi
    # Docker's own disk: the restored database plus the api image (about 1.5 GB).
    local need_docker=$(( DB_BYTES / 1024 * 2 + 3 * 1024 * 1024 ))
    local free_docker
    free_docker=$(docker run --rm --pull=missing "$PG_IMAGE" df -Pk /var/lib/postgresql 2>/dev/null | awk 'NR == 2 {print $4}')
    if [ -n "$free_docker" ] && [ "$free_docker" -ge "$need_docker" ]; then
        pass "Docker disk: $(human $((free_docker * 1024))) free, about $(human $((need_docker * 1024))) needed."
    else
        bad "Docker disk: ${free_docker:+$(human $((free_docker * 1024)))} free, about $(human $((need_docker * 1024))) needed."
        todo "Docker Desktop > Settings > Resources > Disk usage limit: raise it, or run 'docker system prune' to free space. Then run: bash drill.sh --check"
        ok=0
    fi

    if [ -e "$DRILL_DIR" ]; then
        warn "A folder ~/genos-drill.noindex is left over from an earlier run. The drill deletes it when it starts."
    fi

    [ "$ok" = 1 ]
}

# ------------------------------------------------------------- the files --
write_counts_sql() {
    cat > counts.sql <<'SQL'
select 'rows', table_name,
       (xpath('/row/c/text()',
              query_to_xml(format('select count(*) as c from public.%I', table_name),
                           false, true, '')))[1]::text::bigint::text
  from information_schema.tables
 where table_schema = 'public' and table_type = 'BASE TABLE'
union all
select 'seq', sequencename, coalesce(last_value, 0)::text
  from pg_sequences
 where schemaname = 'public'
order by 1, 2;
select 'yjs', count(*), md5(string_agg(document_name || ':' || md5(data), ',' order by document_name))
  from yjs_documents;
SQL
}

write_verify_py() {
    cat > verify.py <<'PY'
# Signs in by email on the restored copy and opens a task, a note and a file.
# Prints no titles, file names or other content: only OK/FAIL and sizes.
# Exit codes: 2 = sign-in refused, 3 = two-factor step failed, 1 = other.
import getpass, json, os, sys, urllib.error, urllib.request
from urllib.parse import quote

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "apis.settings")
import django

django.setup()
from django.apps import apps

TASK_ID = int(os.environ.get("TASK_ID") or 3340)
NOTE_ID = int(os.environ.get("NOTE_ID") or 319)


def call(path, body=None, token=None, fail_code=1):
    req = urllib.request.Request("http://localhost:8000" + path)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if body is not None:
        req.data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as err:
        print(f"FAIL {path.split('?')[0]}: HTTP {err.code}")
        sys.exit(fail_code)


email = input("Genos email: ").strip()
signed = call(
    "/api/v2/user/signin/", {"email": email, "password": getpass.getpass("Genos password: ")}, fail_code=2
)
if signed.get("mfa_required"):
    code = input("Two-factor code (from your authenticator app): ").strip()
    signed = call("/api/v2/user/signin/mfa/", {"mfa_token": signed["mfa_token"], "code": code}, fail_code=3)
token = signed["access"]
if str(signed.get("email", "")).lower() != email.lower():
    print("FAIL: signed in, but the stored email does not decrypt to the one typed")
    sys.exit(3)
print("OK sign-in by email (both keyrings work)")

Task = apps.get_model("origin", "TaskMaster")
task = Task.objects.filter(task_id=TASK_ID).first()
if task is None:
    print(f"FAIL: task {TASK_ID} is not in the copy")
    sys.exit(1)
rows = call(
    f"/api/v2/task/getTask/?team_id={task.team_id}&project_id={task.project_id}"
    f"&task_id={TASK_ID}&attachments=meta",
    token=token,
)
if not rows:
    print("FAIL: the task is not returned")
    sys.exit(1)
print(f"OK task {rows[0]['displayId']} opens (title {len(rows[0]['title'])} characters)")

Note = apps.get_model("origin", "TaskNoteMaster")
note = Note.objects.filter(note_id=NOTE_ID).first()
if note is None:
    print(f"FAIL: note {NOTE_ID} is not in the copy")
    sys.exit(1)
got = call(f"/api/v2/note/task/single/?team_id={note.team_id}&note_id={NOTE_ID}", token=token)
print(f"OK note {NOTE_ID} opens (title {len(got['title'])} characters)")

files = apps.get_model("origin", "TaskAttachments").objects.order_by("-pk")
for name in (str(row.attached_file) for row in files[:50]):
    req = urllib.request.Request("http://localhost:8000/media/" + quote(name))
    req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            size = len(res.read())
    except urllib.error.HTTPError:
        continue
    print(f"OK an uploaded file opens through the api ({size} bytes)")
    break
else:
    print("FAIL: none of the newest 50 task attachments could be opened")
    sys.exit(1)
PY
}

# Compare the two count files. Prints a one-line verdict in COUNTS_RESULT and
# returns 1 on a real failure (a table missing, or far lower on the copy).
compare_counts() {
    if diff -q src-counts.txt dst-counts.txt >/dev/null; then
        COUNTS_RESULT="every row count, sequence and document hash matches"
        pass "$COUNTS_RESULT."
        return 0
    fi
    local verdict
    verdict=$(awk '
        NR == FNR { src[$1 " " $2] = $3; nsrc++; next }
        { dst[$1 " " $2] = $3 }
        END {
            bad = 0; small = 0
            for (k in src) {
                split(k, p, " ")
                if (!(k in dst)) {
                    if (p[1] == "yjs") { small++; continue }
                    printf "      missing on the copy: %s %s\n", p[1], p[2]; bad++; continue
                }
                if (src[k] == dst[k]) continue
                if (p[1] == "rows" && dst[k] + 10 < src[k] * 0.9) {
                    printf "      far lower on the copy: table %s production %s, copy %s\n", p[2], src[k], dst[k]; bad++
                } else {
                    printf "      small difference: %s %s production %s, copy %s\n", p[1], p[2], src[k], dst[k]; small++
                }
            }
            for (k in dst) if (!(k in src)) {
                split(k, p, " ")
                if (p[1] == "yjs") continue
                printf "      only on the copy: %s %s\n", p[1], p[2]; small++
            }
            if (nsrc < 20) { printf "      production counts look incomplete\n"; bad++ }
            printf "VERDICT %d %d\n", bad, small
        }' src-counts.txt dst-counts.txt)
    printf '%s\n' "$verdict" | grep -v '^VERDICT' | head -n 30
    local nbad nsmall
    nbad=$(printf '%s\n' "$verdict" | awk '/^VERDICT/ {print $2}')
    nsmall=$(printf '%s\n' "$verdict" | awk '/^VERDICT/ {print $3}')
    if [ -z "$nbad" ] || [ "$nbad" -gt 0 ]; then
        COUNTS_RESULT="FAIL: $nbad table(s) missing or far lower, $nsmall small difference(s)"
        return 1
    fi
    COUNTS_RESULT="match except $nsmall small difference(s) (production kept writing after the dump)"
    pass "Counts: $COUNTS_RESULT."
    warn "Small differences on busy tables (events, tokens, heartbeats) are expected."
}

start_api() {
    docker rm -f "$C_API" >/dev/null 2>&1
    # The keys go to this one command only (not exported, not on its command line).
    FIELD_ENCRYPTION_KEYS="$FIELD_ENCRYPTION_KEYS" BLIND_INDEX_KEYS="$BLIND_INDEX_KEYS" \
    docker run -d --name "$C_API" --network "$NET" \
        -e PORT=8000 -e DJANGO_DEBUG=true -e ALLOWED_HOSTS=localhost \
        -e DATABASE_URL="postgresql://postgres:drill@$C_PG:5432/restored?sslmode=disable" \
        -e REDIS_URL="redis://$C_REDIS:6379/1" \
        -e DJANGO_MEDIA_ROOT=/drill-media -v "$VOL_MEDIA:/drill-media:ro" \
        -e FIELD_ENCRYPTION_KEYS -e BLIND_INDEX_KEYS \
        "$IMG_API" >/dev/null || return 1
    local i=0
    until docker exec "$C_API" python -c \
        "import socket; socket.create_connection(('localhost', 8000), 2)" >/dev/null 2>&1; do
        i=$((i + 1))
        if [ "$i" -gt 90 ] || [ "$(docker inspect -f '{{.State.Running}}' "$C_API" 2>/dev/null)" != true ]; then
            echo "      The api did not start. Its last error lines:"
            docker logs --tail 40 "$C_API" 2>&1 | grep -E 'Error|Exception|error:' | tail -n 5 | cut -c1-160 | sed 's/^/        /'
            return 1
        fi
        sleep 2
    done
}

ask_keyrings() {
    say "Open your password manager (or your offline copy of the keys). If you have no offline copy, use Railway: backend-django > Variables > click the eye next to each name > copy."
    say "Paste each key and press Enter. Nothing appears on the screen while you paste: that is normal."
    FIELD_ENCRYPTION_KEYS=""; BLIND_INDEX_KEYS=""
    while [ -z "$FIELD_ENCRYPTION_KEYS" ]; do
        read -rsp 'FIELD_ENCRYPTION_KEYS: ' FIELD_ENCRYPTION_KEYS; echo
        [ -n "$FIELD_ENCRYPTION_KEYS" ] || echo "      Empty. Paste it again."
    done
    while [ -z "$BLIND_INDEX_KEYS" ]; do
        read -rsp 'BLIND_INDEX_KEYS: ' BLIND_INDEX_KEYS; echo
        [ -n "$BLIND_INDEX_KEYS" ] || echo "      Empty. Paste it again."
    done
}

# =================================================================== main ==
echo "${BOLD}Genos restore drill${OFF} ($MODE mode)"

if ! preflight; then
    echo
    echo "${RED}${BOLD}Not ready: $FAILS problem(s) above.${OFF} Fix each one as its 'What to do' line says, then run: bash drill.sh --check"
    exit 1
fi

if [ "$MODE" = check ]; then
    echo
    echo "${GREEN}${BOLD}Everything is ready for the drill.${OFF}"
    echo "On the day: open Terminal, then type:"
    echo "    bash $SCRIPT_DIR/drill.sh"
    exit 0
fi

echo
echo "${BOLD}Before you start${OFF}"
say "The drill takes about 40 minutes. Keep this window open and the Mac awake and plugged in. It copies production's database and uploads to this Mac (reading only), restores them into throwaway containers that cannot reach the internet, checks them, and deletes everything at the end, also if something fails or you press Ctrl-C."
say "Have open: the Railway dashboard (project $PROJECT_NAME, environment $ENV_NAME), your password manager, and your authenticator app."
say "In the Railway dashboard, NEVER click Restore and NEVER click Deploy today."
read -rp "Press Enter to start (or Ctrl-C to stop): " _

STARTED=1
REPORT=1
if [ "$TEST_ON_LINUX" != 1 ] && command -v caffeinate >/dev/null 2>&1; then
    caffeinate -dims -w $$ >/dev/null 2>&1 &
    CAFF_PID=$!
fi

# ------------------------------------------------------- prepare (step 4) --
section "Prepare the work folder and the api program"
docker rm -f -v "$C_API" "$C_PG" "$C_REDIS" >/dev/null 2>&1
docker volume rm "$VOL_PG" "$VOL_MEDIA" >/dev/null 2>&1
docker network rm "$NET" >/dev/null 2>&1
case "$DRILL_DIR" in */genos-drill.noindex) rm -rf "$DRILL_DIR" ;; esac
mkdir -p "$DRILL_DIR" && cd "$DRILL_DIR" || die "could not create ~/genos-drill.noindex" "copy this screen to the master."
if [ "$TEST_ON_LINUX" != 1 ]; then
    tmutil addexclusion "$DRILL_DIR" >/dev/null 2>&1 \
        && pass "~/genos-drill.noindex created, kept out of Time Machine." \
        || warn "~/genos-drill.noindex created; could not keep it out of Time Machine (it is deleted at the end anyway)."
else
    pass "~/genos-drill.noindex created."
fi
write_counts_sql
write_verify_py

say "Building the api program from the code production runs (genos-api main). This takes 2 to 10 minutes and the screen stays quiet."
git -C "$API_DIR" fetch -q origin || die "git fetch failed in $API_DIR" "check the internet connection, then run the drill again."
API_SHA=$(git -C "$API_DIR" rev-parse --short origin/main)
if git -C "$API_DIR" archive origin/main | docker build -q -t "$IMG_API" - > build.log 2>&1; then
    pass "api program built (genos-api main $API_SHA)."
else
    tail -n 15 build.log | sed 's/^/      /'
    die "the api program did not build" "copy this screen to the master."
fi
docker pull -q "$PG_IMAGE" >/dev/null && docker pull -q redis:7-alpine >/dev/null \
    || die "could not download $PG_IMAGE or redis:7-alpine" "check the internet connection, then run the drill again."
pass "Postgres ($PG_IMAGE) and Redis downloaded."

# ------------------------------------------------- Railway backups (look) --
section "Look at Railway's backups (look only, do not click Restore)"
say "In the Railway dashboard: click the Postgres box, then the 'Backups' tab. The top row is the newest backup. Read how old it is (for example '6 hours ago')."
read -rp "How old is the newest Postgres backup? (for example: 6 hours; type none if the list is empty): " RPO_PG
RPO_PG=$(printf '%s' "$RPO_PG" | tr -cd 'A-Za-z0-9 .,:-' | cut -c1-40)
[ -n "$RPO_PG" ] || RPO_PG="not given"
say "Now click the backend-django box, then 'Backups' (that is the uploads volume)."
read -rp "How old is the newest backend-django backup? (for example: 20 hours; or none): " RPO_MEDIA
RPO_MEDIA=$(printf '%s' "$RPO_MEDIA" | tr -cd 'A-Za-z0-9 .,:-' | cut -c1-40)
[ -n "$RPO_MEDIA" ] || RPO_MEDIA="not given"
case "$RPO_PG $RPO_MEDIA" in
    *none*|*None*|*NONE*) warn "A service shows no backup. The drill goes on; tell the master, the schedule must be turned on." ;;
    *) pass "Backup ages noted: Postgres $RPO_PG, uploads $RPO_MEDIA." ;;
esac

# --------------------------------------------------- copy from production --
section "Copy the database from production (read-only, about 5 minutes)"
say "Do not change anything in Genos until the next two steps are done."
T_COPY_TAKEN=$(now_iso)
t0=$(now_s)
rw_ssh "$SVC_PG" 'pg_dump "$DATABASE_URL" -Fc --no-owner --no-privileges | base64' \
    | tr -d '\r' | base64 -d > prod.dump \
    || die "the database copy did not finish" "run the drill again. If it fails twice, tell the master (fallback: BACKUP_RESTORE.md section 2.2)."
DUMP_SECS=$(( $(now_s) - t0 ))
SIZE_DUMP=$(human "$(bytes_of prod.dump)")
ntables=$(docker run --rm -i --network none "$PG_IMAGE" pg_restore --list < prod.dump 2>/dev/null | grep -c 'TABLE DATA')
# Read the whole file (not only its table of contents): a copy cut off midway fails here.
if [ "${ntables:-0}" -ge 20 ] \
    && docker run --rm -i --network none "$PG_IMAGE" pg_restore -f /dev/null < prod.dump >/dev/null 2>&1; then
    pass "Database copied: $SIZE_DUMP, $ntables tables, in $(dur "$DUMP_SECS")."
else
    die "the copy is incomplete or broken ($SIZE_DUMP, ${ntables:-0} tables)" "run the drill again. If it fails twice, tell the master."
fi

say "Counting rows on production (numbers only, no content)."
Q=$(base64 < counts.sql | tr -d '\n')
rw_ssh "$SVC_PG" "echo $Q | base64 -d | PGOPTIONS='-c default_transaction_read_only=on' psql -X -P pager=off -v ON_ERROR_STOP=1 \"\$DATABASE_URL\" -At -F' '" \
    | tr -d '\r' > src-counts.txt
if tail -n 1 src-counts.txt | grep -q '^yjs ' && [ "$(grep -c '^rows ' src-counts.txt)" -ge 20 ]; then
    pass "Production counted: $(grep -c '^rows ' src-counts.txt) tables."
else
    grep -E 'ERROR|FATAL|error' src-counts.txt | head -n 2 | cut -c1-160 | sed 's/^/      /'
    die "counting on production did not work" "run the drill again; if it fails twice, copy this screen to the master."
fi

section "Copy the uploads from production (read-only)"
t0=$(now_s)
# The checksum list first: a file uploaded in between is then only extra in the archive.
rw_ssh "$SVC_API" 'cd "${DJANGO_MEDIA_ROOT:-$RAILWAY_VOLUME_MOUNT_PATH}" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum' \
    | tr -d '\r' > media.sha256 \
    || die "the list of upload checksums did not finish" "run the drill again."
rw_ssh "$SVC_API" 'cd "${DJANGO_MEDIA_ROOT:-$RAILWAY_VOLUME_MOUNT_PATH}" && tar -czf - . | base64' \
    | tr -d '\r' | base64 -d > media.tgz \
    || die "the uploads copy did not finish" "run the drill again; if it fails twice, copy this screen to the master."
MEDIA_SECS=$(( $(now_s) - t0 ))
tar -tzf media.tgz >/dev/null 2>&1 || die "the uploads copy is broken" "run the drill again."
N_FILES=$(wc -l < media.sha256 | tr -d ' ')
SIZE_MEDIA=$(human "$(bytes_of media.tgz)")
pass "Uploads copied: $SIZE_MEDIA, $N_FILES files, in $(dur "$MEDIA_SECS")."

# ------------------------------------------------------------- restore --
section "Restore into throwaway containers (the restore clock starts now)"
say "The containers sit on a network with no internet: the copy cannot send mail or anything else."
t_rto=$(now_s)
docker network create --internal "$NET" >/dev/null || die "could not create the docker network" "copy this screen to the master."
docker volume create "$VOL_PG" >/dev/null || die "could not create the docker volume" "copy this screen to the master."
docker run -d --name "$C_PG" --network "$NET" -e POSTGRES_PASSWORD=drill \
    -v "$VOL_PG:/var/lib/postgresql" "$PG_IMAGE" >/dev/null || die "Postgres did not start" "copy this screen to the master."
docker run -d --name "$C_REDIS" --network "$NET" redis:7-alpine >/dev/null || die "Redis did not start" "copy this screen to the master."
i=0
until docker exec "$C_PG" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; do
    i=$((i + 1)); [ "$i" -gt 120 ] && die "Postgres did not become ready" "copy this screen to the master."
    sleep 1
done
docker exec "$C_PG" createdb -U postgres restored || die "could not create the database" "copy this screen to the master."
if docker exec -i "$C_PG" pg_restore -U postgres -d restored --no-owner --no-privileges --exit-on-error \
    < prod.dump > restore.log 2>&1; then
    pass "Database restored."
else
    grep 'TOC entry' restore.log | head -n 2 | sed 's/.*TOC entry/      TOC entry/' | cut -c1-120
    die "the restore stopped with an error" "copy this screen to the master: that is a real finding."
fi
# Unpacked inside Docker (a case-sensitive Linux disk), not on the Mac's disk.
docker volume create "$VOL_MEDIA" >/dev/null \
    && docker run --rm -i --network none -v "$VOL_MEDIA:/m" "$PG_IMAGE" tar -xzf - -C /m < media.tgz \
    || die "the uploads did not unpack" "copy this screen to the master."
pass "Uploads unpacked."

section "Compare the counts (copy against production)"
docker exec -i "$C_PG" psql -U postgres -d restored -At -F' ' < counts.sql > dst-counts.txt \
    || die "counting on the copy did not work" "copy this screen to the master."
compare_counts || die "$COUNTS_RESULT" "copy this screen to the master: a restore that loses tables is a real finding."

section "Start the api on the copy, with your two keys"
ask_keyrings
start_api || die "the api did not start on the copy" "copy this screen to the master."
pass "The api runs on the copy."
plan=$(docker exec "$C_API" python manage.py migrate --plan 2>&1 | tail -n 3)
if printf '%s' "$plan" | grep -q "No planned migration operations"; then
    MIGRATE_RESULT="none needed (the copy matches main)"
    pass "Migrations: none needed."
else
    say "The code on main is newer than production's last deploy; bringing the copy up to date (the copy only)."
    if docker exec "$C_API" python manage.py migrate >/dev/null 2>&1; then
        MIGRATE_RESULT="main was ahead of production; migrated the copy"
        pass "Migrations applied to the copy."
    else
        MIGRATE_RESULT="FAIL: migrate on the copy"
        die "migrating the copy failed" "copy this screen to the master."
    fi
fi

section "Sign in by email on the copy, open a task, a note and a file"
say "Type your Genos email, then your password (it does not show), then the 6-digit code from your authenticator app. This signs in to the COPY on this Mac, not to genosai.dev."
docker cp verify.py "$C_API:/tmp/verify.py" >/dev/null
if [ "$NO_PASSWORD" = 1 ]; then
    say "Set a drill-only password on the copy (never on production). Use a new one you will not reuse."
    docker exec -it "$C_API" python manage.py shell -c "
from getpass import getpass
from django.contrib.auth import get_user_model
u = get_user_model().objects.with_email(input('Genos email: ').strip()).first()
assert u, 'no account for that email: check BLIND_INDEX_KEYS'
u.set_password(getpass('Drill-only password: ')); u.is_email_verified = True; u.save()
" || die "could not set the drill-only password" "check BLIND_INDEX_KEYS and run the drill again."
fi
while :; do
    docker exec -it -e TASK_ID="$TASK_ID" -e NOTE_ID="$NOTE_ID" "$C_API" python /tmp/verify.py
    rc=$?
    if [ "$rc" = 0 ]; then
        VERIFY_RESULT="OK (sign-in by email with two-factor, task, note, file)"
        pass "Sign-in, task, note and file work on the copy: both keys are right."
        break
    fi
    # Not counted as a failed check yet: you can try again.
    case "$rc" in
        2) echo "${RED}FAIL${OFF}  Sign-in refused: a wrong password, or a wrong BLIND_INDEX_KEYS." ;;
        3) echo "${RED}FAIL${OFF}  The two-factor step failed: a wrong or old code (wait for a fresh one), or a wrong FIELD_ENCRYPTION_KEYS." ;;
        *) echo "${RED}FAIL${OFF}  A check failed (see the FAIL line above)." ;;
    esac
    say "Type p to try again with the same keys (if you mistyped the password or code), k to paste both keys again, or q to stop."
    read -rp "p / k / q: " choice
    case "$choice" in
        p|P) ;;
        k|K) ask_keyrings
             start_api || die "the api did not start on the copy" "copy this screen to the master."
             docker cp verify.py "$C_API:/tmp/verify.py" >/dev/null ;;
        *)   VERIFY_RESULT="FAIL (exit $rc)"
             die "sign-in or opening items failed on the copy" "copy this screen to the master." ;;
    esac
done

section "Files: every upload, and every row that names one"
nokfiles=$(docker exec -i "$C_API" sh -c 'cd /drill-media && sha256sum -c - 2>/dev/null' < media.sha256 | grep -c ': OK$')
nbadfiles=$((N_FILES - nokfiles))
if [ "$N_FILES" -gt 0 ] && [ "$nbadfiles" = 0 ]; then
    FILES_RESULT="all $N_FILES files match production's checksums"
    pass "Files: $FILES_RESULT."
else
    FILES_RESULT="FAIL: $nbadfiles of $N_FILES files differ or are missing"
    bad "Files: $FILES_RESULT."
fi
mc=$(docker exec "$C_API" python manage.py media_check 2>&1)
if printf '%s\n' "$mc" | grep -q "Every referenced file is present."; then
    MEDIA_CHECK_RESULT="every referenced file is present"
    pass "media_check: $MEDIA_CHECK_RESULT."
else
    MEDIA_CHECK_RESULT="missing files: $(printf '%s\n' "$mc" | grep -E '^[A-Za-z].*checked' | tr '\n' ';' | cut -c1-200)"
    warn "media_check found rows whose file is missing (counts below; names not shown)."
    printf '%s\n' "$mc" | grep -E '^[A-Za-z].*checked' | sed 's/^/      /'
    say "      That may already be so on production (a finding to file, not a failed restore). Tell the master the numbers."
fi

section "Erasure replay (dry run: writes nothing)"
since=$(docker exec "$C_API" python -c \
    "from datetime import datetime, timedelta, timezone as z; print((datetime.now(z.utc) - timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ'))")
er=$(docker exec "$C_API" python manage.py replay_erasures --since "$since" 2>&1)
er_rc=$?
if [ "$er_rc" = 0 ] && printf '%s\n' "$er" | grep -q "DRY RUN"; then
    ERASURE_RESULT="dry run OK ($(printf '%s\n' "$er" | grep -E 'logged erasure' | sed 's/^ *//'))"
    pass "Erasure replay: $ERASURE_RESULT."
else
    ERASURE_RESULT="FAIL"
    printf '%s\n' "$er" | tail -n 3 | cut -c1-160 | sed 's/^/      /'
    bad "The erasure replay did not run."
fi
RTO_SECS=$(( $(now_s) - t_rto ))
pass "Restore clock stopped: $(dur "$RTO_SECS") from the start of the restore to verified."

SIZE_DB=$(docker exec "$C_PG" psql -U postgres -d restored -Atc "select pg_size_pretty(pg_database_size('restored'))" 2>/dev/null)

if [ "$FAILS" = 0 ]; then
    RESULT="PASS"
else
    RESULT="FAIL: $FAILS check(s) failed (see the lines above)"
fi
CURRENT_STEP="done"
echo
say "The drill is finished. The clean-up runs now, then the block to copy."
exit 0
