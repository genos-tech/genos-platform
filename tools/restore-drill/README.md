# Restore drill script

One script for the restore drill in genos-docs
`operations/RESTORE_DRILL_CHECKLIST.md` (MIP-2248). It runs the checklist's
commands in order, says in plain words what each step does, prints **PASS**
or **FAIL** after it, and says what to do on a FAIL.

It copies production's database and uploads **read-only** to the Mac,
restores them into throwaway Docker containers that cannot reach the
internet, checks them, prints the figures to send, and deletes everything it
made. The clean-up runs on every exit: a normal end, a failure, Ctrl-C, or a
closed window.

## On the Mac

**The day before (2 minutes): check that everything is ready.** This reads
no production data: it asks Postgres only for its version number and size,
and backend-django only for the size of the uploads folder.

1. Open **Terminal** (Spotlight: press Cmd+Space, type `Terminal`, press Enter).
2. Make sure Docker Desktop is running (the whale icon in the menu bar).
3. Get the newest version of the script. Type this and press Enter:

   ```
   git -C ~/git/genos-split/genos-platform checkout main && git -C ~/git/genos-split/genos-platform pull
   ```

4. Type this and press Enter:

   ```
   bash ~/git/genos-split/genos-platform/tools/restore-drill/drill.sh --check
   ```

5. Every line should say **PASS**. Each **FAIL** line has a "What to do" line
   under it. Do that, then run the same command again.

**The drill (about 40 minutes).** Have open: the Railway dashboard (project
`genos`, environment `production`), your password manager with
`FIELD_ENCRYPTION_KEYS` and `BLIND_INDEX_KEYS`, and your authenticator app.
Plug the Mac in.

**First tell the master "starting drill"** and wait for its answer that
merges and deploys are held. The database copy holds read locks for a few
minutes; a genos-api deploy with a database change in that window would make
every request wait. The script asks you to confirm this, and prints
**drill copy done** when the locks are gone: tell the master then, and merges
resume. During the copy, watch memory on Postgres and backend-django
(dashboard: the service, then **Metrics**); press Ctrl-C if either nears its
limit. Then type:

```
bash ~/git/genos-split/genos-platform/tools/restore-drill/drill.sh
```

It asks you only for:

- how old the newest Railway backup is, for Postgres and for backend-django
  (it tells you where to click: the service box, then **Backups**; **look
  only, never click Restore**);
- the two keys (pasted; nothing shows on the screen, that is normal);
- your Genos email, password and two-factor code (this signs in to the copy
  on your Mac, not to genosai.dev).

If you sign in to Genos only with Google or GitHub, add `--no-password`: the
drill then sets a drill-only password on the copy (never on production).

At the end it prints a block between two lines. Copy it to the master. It
holds the date, sizes, RTO, RPO, the result of each check, and when the copy
was taken and deleted. Write in it where the keys came from (your offline
copy, or the Railway dashboard).

To stop at any time, press **Ctrl-C** and wait for the "Clean-up" line. A
stop during the copy steps then checks, read-only, that no drill command is
still running on production, and says what to do if one is. To run that
check again later: `bash ~/git/genos-split/genos-platform/tools/restore-drill/drill.sh --sessions`.

Keys you press while the drill works never reach production: every server
command gets its input from `/dev/null`, and typed-ahead keys are thrown away
before the next question.

## What it never does

- It never restores onto Railway, never clicks or calls Restore or Deploy,
  and never changes a variable. On Railway it only runs `pg_dump`, a counting
  query and a `pg_stat_activity` query (read-only sessions), and `find`,
  `wc`, `du`, `sha256sum`, `tar -c` and a look at the process list (all
  reads), through `railway ssh`, pinned to the `production` environment.
  Every one is a fixed string in the script; nothing typed reaches them.
- On the server every command runs under `nice -n 19` and `timeout` (60
  minutes at most for the copies, 15 for queries), so it ends by itself even
  if the Mac disconnects. Database sessions are named `genos-drill`, and
  `pg_dump` gives up after 20 seconds rather than queue behind a lock. The
  uploads travel as plain `tar` (no compression, less CPU on the server).
- Each copy travels between a start line and an end line that carries the
  server command's exit code; server error text is sent to `/dev/null` on
  the server. A copy cut short, a failed command or a changed byte is a FAIL.
- `pg_restore` runs only inside the local container `genos-drill-pg`.
- The keys are read with hidden input, passed to the container by name (not
  on the command line), and unset at the end. Nothing it prints holds a key,
  a password, a title or a file name: only counts, sizes and OK/FAIL.
- The copy sits in `~/genos-drill.noindex`. Spotlight skips it, and Time
  Machine is told to skip it before any data lands there; local snapshots
  macOS takes during the drill may still hold it until macOS removes them
  (usually within 24 hours), on the same encrypted disk. The uploads are
  unpacked inside Docker, not on the Mac's disk. At the end the clipboard is
  emptied (the keys were pasted).
- A PASS needs: matching counts (a table with rows on production and none on
  the copy fails), every upload's checksum, a checksum list as long as the
  server's own file count, a non-empty archive, `media_check` finishing with
  at most a minority of files missing, and a clean-up that left nothing. Any
  left-over data makes the result FAIL and the exit code non-zero.
- It refuses to run on Linux (the copy holds every customer's data, and
  agents work on the Ubuntu machine).

## What a rehearsal can and cannot prove

Rehearsed on 2026-12-11 on Linux, under bash 3.2.57 (the version macOS
ships), against a local stand-in: a seeded demo workspace on Postgres 18 with
uploads and a user with two-factor on. `railway` is replaced by a fake that,
like an ssh session with a terminal, passes this side's input through to the
server command, runs it in a pseudo-terminal (CRLF line ends, error text
mixed into the output), prints a login banner, and keeps the server command
running when this side is stopped (the worst case). Fault switches in the
stand-in (`standin.sh hooks`) add server-side error text and delays, a stuck
`pg_dump`, and a cut-short checksum list. Runs, each checked by `drive.py`:

- `check`: PASS.
- `noisy`: keys pressed during both copies and error text on the server:
  PASS, every count and checksum matches. The same run against the earlier
  script (c8e9157) broke the copy (`base64: truncated input`).
- `wrongkey`, `wrongfield`: a wrong key first, then the right ones: PASS.
- `mediacrash`: `media_check` crashes on the copy: FAIL, exit 1.
- `truncate`: the checksum list loses a line: FAIL before the restore.
- `stuck`: Ctrl-C while `pg_dump` hangs: the stop reports the drill session
  still open on production.
- `leftover`: a container the clean-up cannot remove: FAIL, exit 1.
- `ctrlc`: Ctrl-C at the key prompt: nothing left.
- `refuse`: refused on Linux without the test switch.

After each run no container, volume, network, image or
`~/genos-drill.noindex` was left, and no key or password appeared in the
output.

**Only the real run can prove:** `railway ssh` into the Postgres and
backend-django services from the Mac (the `--check` mode tests both, and the
copy path with its end line, without reading data); whether `railway ssh`
opens a terminal, passes the exit code on, and ends the server command on
disconnect (the script no longer depends on any of the three: the end line
carries the exit code, input is `/dev/null`, and `timeout` ends server
commands); the macOS-only commands (`fdesetup`, `tmutil`, `caffeinate`,
`pbcopy`); the real load on production; and the real sizes and times.

**If `railway ssh` into Postgres does not work**, the fallback is genos-docs
`operations/BACKUP_RESTORE.md` §2.2: turn the Postgres TCP proxy on, dump
over it, turn it **off** again and check that it is off. Tell the master
first; that path is not scripted.

## Rehearsing it again (Linux, for agents)

`rehearsal/` holds the stand-in. Never point it at production.

```bash
cd tools/restore-drill/rehearsal
docker build -q -t drill-runner-bash32 -f runner.Dockerfile .
./standin.sh up /path/to/genos-api            # about a minute
./standin.sh hooks                            # fault switches, off until a scenario sets one
WORK=$(mktemp -d) API_SRC=/path/to/genos-api python3 drive.py check
#   scenarios: check refuse wrongkey wrongfield ctrlc noisy truncate stuck leftover
#   mediacrash (give it its own WORK: it commits a crash into the clone)
./standin.sh down
```

`drive.py` runs `drill.sh` in a bash 3.2 container that uses the host's
Docker, answers the prompts like a person would (pexpect), and fails if a key
or the password shows up in the output. `DRILL_TEST_ON_LINUX=1` is the test
switch that lets the script run on Linux; never set it on the Mac.
