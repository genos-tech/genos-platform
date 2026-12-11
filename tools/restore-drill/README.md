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
Plug the Mac in. Then type:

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

To stop at any time, press **Ctrl-C** and wait for the "Clean-up" line.

## What it never does

- It never restores onto Railway, never clicks or calls Restore or Deploy,
  and never changes a variable. On Railway it only runs `pg_dump`, a counting
  query, `tar` and `sha256sum` (all reads), through `railway ssh`, pinned to
  the `production` environment.
- `pg_restore` runs only inside the local container `genos-drill-pg`.
- The keys are read with hidden input, passed to the container by name (not
  on the command line), and unset at the end. Nothing it prints holds a key,
  a password, a title or a file name: only counts, sizes and OK/FAIL.
- The copy sits in `~/genos-drill.noindex` (Spotlight skips it, Time
  Machine is told to skip it), and the uploads are unpacked inside Docker,
  not on the Mac's disk. Production is read in read-only sessions.
- It refuses to run on Linux (the copy holds every customer's data, and
  agents work on the Ubuntu machine).

## What a rehearsal can and cannot prove

Rehearsed on 2026-12-11 on Linux, under bash 3.2.57 (the version macOS
ships), against a local stand-in: a seeded demo workspace on Postgres 18 with
one upload and a user with two-factor on, and `railway` replaced by a fake
that runs `docker exec -t` (a pseudo-terminal, like `railway ssh`). Runs:
`--check`; the full drill with a wrong `BLIND_INDEX_KEYS` first, then the
right ones (PASS); the same with a wrong `FIELD_ENCRYPTION_KEYS` first (PASS);
Ctrl-C at the key prompt, after the copy and the containers existed; the
refusal on Linux without the test switch. The fake `railway`, like the real
one, works only from the linked folder. A dump cut in half is refused before
the restore. After each run no container,
volume, network, image or `~/genos-drill.noindex` was left, and no key or password
appeared in the output.

**Only the real run can prove:** `railway ssh` into the Postgres and
backend-django services from the Mac (the `--check` mode tests both, and the
copy pipe, without reading data), the macOS-only commands (`fdesetup`,
`tmutil`, `caffeinate`), and the real sizes and times.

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
WORK=$(mktemp -d) API_SRC=/path/to/genos-api python3 drive.py check
#   scenarios: check | refuse | wrongkey | wrongfield | ctrlc
./standin.sh down
```

`drive.py` runs `drill.sh` in a bash 3.2 container that uses the host's
Docker, answers the prompts like a person would (pexpect), and fails if a key
or the password shows up in the output. `DRILL_TEST_ON_LINUX=1` is the test
switch that lets the script run on Linux; never set it on the Mac.
