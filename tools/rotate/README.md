# `rotate`: rotate production secrets (MIP-2687)

The operator's procedure is genos-docs `operations/SECRET_ROTATION.md`. This page is how the tool works.

```bash
tools/rotate/rotate plan                 # every secret, its tier, last rotation, due date
tools/rotate/rotate due                  # only what is due or half-done
tools/rotate/rotate run NAME [NAME ...]  # DRY RUN: the exact steps
tools/rotate/rotate run NAME -e production --project <id>            # dry run with the live names
tools/rotate/rotate run NAME -e production --project <id> --apply    # do it, step by step
tools/rotate/rotate finish NAME ...      # end a 7-day overlap, or say an old key is revoked now
tools/rotate/rotate check [-e ...]       # inventory = catalogue = live names?
```

Python 3 standard library only, plus `railway` (logged in; `railway api` must exist), `openssl`, and
for some secrets `gcloud`, `gh` or `npx wrangler`. No token of its own: it uses the operator's logins.

**Which Python:** any `python3`. One that came without certificates (python.org's on a Mac before
`Install Certificates.command`) uses the system's. If it still cannot verify a server, the run stops
before it changes anything and says how to fix it.

## What is where

| File | What |
| --- | --- |
| genos-docs `operations/SECRETS_INVENTORY.md` | **Which** secrets exist and **when** each was last rotated. The source of truth. Found next to this repo, or `--inventory PATH` |
| `genos_rotate/catalogue.json` | **How** each one is rotated: tier, handler, services, page, checks. `rotate check` and the tests compare it with the inventory and with `.railway/railway.ts` |
| `genos_rotate/rotations.py` | One class per way of rotating |
| `genos_rotate/engine.py` | Rounds, deploys, health checks, rollback |
| `~/.local/state/genos-rotate/<project>/<env>/` | `audit.jsonl` (one line per rotation) and `state.json` (half-done rotations; fingerprints, never a value). Mode 600 |

Tiers: **A** is ours (fully automatic), **B** has a vendor API (the operator's login), **C** is guided.

## Rules the code keeps

- **Dry run unless `--apply`.** A dry run writes nothing and uses no secret value. (It reads names; for
  `JWT` it also asks Railway for backend-django's variables and keeps the two switches.)
- **Production needs a person.** `--apply -e production` refuses without a terminal, asks for a typed
  sentence, then asks before every round and every revocation. `--yes` does nothing there.
- **A value is never shown.** Every value is a `Secret`, whose text is `<Secret>`; all output, errors
  and local files pass a scrubber. Values travel on stdin: a secret in a program's arguments is refused.
- **Checked from here first.** Before anything is changed, and in a dry run with `-e`, the tool asks
  every server it will check. No answer at all from one of them refuses the run. An unhealthy answer is
  a warning and a question, because a rotation can be the repair.
- **"Could not check" is not "unhealthy".** Both undo the round. When the server cannot be asked after
  the undo either, the result is `failed_rollback_unchecked`: the undo was made, nobody has seen it
  work, and nothing is revoked.
- **Rounds.** Each round writes variables (with `skipDeploys`), deploys the services that hold them,
  waits for the new deployments, checks health and that the container loaded the value
  (`manage.py rotation_check`, genos-api). After an OpenSearch round it also asks the api whether
  OpenSearch answers, for up to a few minutes. A failed round is undone by itself and its services deploy
  again. Rounds of several secrets in one `run` are merged, so backend-django deploys once, not ten times.
- **New first, old last.** A vendor's old key is revoked only after the new one is live. A new key
  nobody uses is deleted when the run fails; when an undo is incomplete, nothing is revoked.
- **References stay references.** A variable stored as `${{other.NAME}}` is deployed, never overwritten.
- **Declared first.** A variable that does not exist yet is refused unless `.railway/railway.ts`
  declares it: the next `railway config apply` would delete it.
- **Two values stop the run.** A service with a stale pasted copy is named, and nothing is written.
- **A key whose old value starts to expire when the new one is made** (Stripe) is prepared last, and a
  failed run says so loudly.
- **Killed runs.** SIGHUP and SIGTERM undo like Ctrl-C. After a real kill, the record holds the key ids.
- **Crons run once when they deploy.** Every cron here tolerates that (it was done on 2026-11-21).

## Adding a secret

1. Add its row to `SECRETS_INVENTORY.md`, with a **Last rotated** cell.
2. Add an entry to `catalogue.json`. `random` (our own value) and `guided` (a dashboard) need no code.
3. Run the tests: `cd tools/rotate && python3 -B -m unittest discover -s . -t . -p 'test_*.py'`.
   They use fakes for Railway, `gh`, `gcloud` and every vendor, and look for leaked values in all
   output, files and program arguments.
