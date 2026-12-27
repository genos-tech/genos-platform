# `testenv`: a test environment that is on only during a check (MIP-4091)

A copy of Genos on Railway for looking at a release before people get it. It is made for one run and
deleted after it. **Its first start costs money (cents): tell Ken before it.**

```bash
tools/testenv/testenv status                     # is it on, until when, this month's use
tools/testenv/testenv up                         # DRY RUN: cost, commits, services. Creates nothing
tools/testenv/testenv up --apply --yes --hours 1 --api <commit> --frontend <commit> ...
tools/testenv/testenv check                      # pass (exit 0) or fail (exit 1), about 10 seconds, at most 2 minutes
tools/testenv/testenv down --apply --yes         # stop and delete everything
```

`up` takes a branch, tag or commit for each of `--api --sockets --collab --frontend --platform`
(default `main`) and fixes it to the full commit at the start. Exit codes: 0 good, 1 the check failed,
2 it refused or could not go on. `--hours` counts from the start of `up`, so the builds (about 10 minutes)
are part of it. It says "ready" only once the api, live messages, note editing and the web app all
answer at the public address. It waits 5 minutes after the last start for that (requests that hang can
add up to 2 more); then the start has failed.

The same plan in Docker on your own machine, free, with Railway's own variables and one https address:

```bash
tools/testenv/testenv local up --repos ~/Documents/git/genos-split   # from the commits in those checkouts
tools/testenv/testenv local check
tools/testenv/testenv local down          # the built images stay: docker images 'genos-testenv-local-*'
```

Needs Python 3.11 or newer, `openssl`, and `railway` and `gh` logged in (`local`: Docker and `git`).

## What it is

- **Its own Railway project, `genos-test`**, new and empty each time. Not a second environment inside
  `genos`: Railway's "duplicate" copies production's variables, and here there is nothing to copy.
  `down` deletes only a project with this name, this tool's mark and one environment `test`.
- **Eight services**: api, sockets, collab, web, Postgres, Redis, OpenSearch, and `embed`, our free
  stand-in for the paid embedding service. No scheduled job runs, so new text is not indexed for search.
- **No disk.** Data lives in the containers and is gone with them, so nothing keeps costing.
- **One public address**, the web app's (`https://...up.railway.app`). A small server in front of it
  ([`one-address.cjs`](genos_testenv/one-address.cjs)) passes the api, live messages and note editing on
  over the private network. With an address each, a browser would count them as different sites, and the
  api would refuse the sign-in. Production uses names under one domain; so what `testenv` does **not**
  try is CORS between those names.
- **Data**: the demo workspace that the app's own demo sign-in makes. Never a copy of production.

## The variables

[`services.json`](genos_testenv/services.json) is the allow-list: a service gets the variables in it and
no other. `up` reads them back before anything starts and stops if there is one more or one less.

- Secrets are random and new for each run. They go to Railway on stdin and are not kept here.
- A `${{...}}` reference in the file is written out by `testenv` itself; Railway gets plain values.
  Railway makes a reference to a service that is not deployed yet empty, and the services need each
  other's address. The web front also refuses to start on an address with no host.
- **No key of email, push, Stripe, LiveKit, an AI model, Google, GitHub or Apple can be added**:
  [`plan.py`](genos_testenv/plan.py) refuses the name. OpenAI's two names may only point at the stand-in.
- **Compared with production, twice**: before the project is made, and again with what Railway will
  hand out, before anything starts. One equal value, or an equal part of one (a key in a ring, a
  password in an address), and nothing starts. An `http(s)` or bare `host:port` address on the private
  network, with no password and at most `/api/vN` behind it, is not somebody's value. Only keyed hashes are compared, in memory; the key is random and dies with
  the process. A message names the variable, never the value. A *sealed* variable of production cannot
  be read, so it is not compared; ours are random, or written in `services.json` for everyone to read.
- A feature switch that production has and this list lacks runs at its default. `up` prints those names.

## Who gets in

Anyone who has the address can open it. They can use the demo, no more: a sign-up is held at the email step, and no email leaves (`check` tests this each time).
Search robots get a `robots.txt` that refuses all and a `noindex` header. The internal routes of the live
message and note servers have no public address. `check` writes, so it takes no address: it only ever
talks to the project this tool made.

## The time limit

Every service is started by one command (`START` in `plan.py`) that ends it at a fixed time, with
Railway's restart rule `NEVER`.

| | |
| --- | --- |
| Works with your computer off | yes: it runs inside the containers on Railway |
| A restart or redeploy after the time | ends at once |
| Deletes the project | **no**. The empty shell stays and runs nothing; the next `down` removes it, and `up` refuses while it is there |
| Depends on | Railway keeping `NEVER`. `up` reads the setting back; that it holds on Railway is only seen at the first real start |
| Does not cover | an `up` killed so hard (power cut) before a service got its command: that service has not started, so it costs nothing |

`up` cleans up after itself when a start fails or is interrupted. `--keep-failed` leaves it, to read logs.

## Cost

Prices: memory $0.000231 per GB and minute, CPU $0.000463 per CPU and minute, builds free
([Railway, read 2026-12-27](https://docs.railway.com/reference/pricing/plans)).

| | 1 hour | 3 hours |
| --- | --- | --- |
| Expected: 1.8 GB and 0.15 CPU, measured on the local copy | 3 cents | 9 cents |
| At most: every service at its full limit all the time | 20 cents | 60 cents |

Network traffic is not in it (5 cents per GB; a check moves a few MB).

**Railway stops every service, production too, at the workspace's monthly limit.** So `up` first reads
the use and the limit, works out where the month ends at today's pace, adds the most this run can cost and
$3 kept free, and refuses when that passes the limit.

## With `tools/release`

They share no code, and `release` does not call this yet. It knows the commits; the lines for it:

```bash
testenv up --apply --yes --hours 1 --api $A --sockets $S --collab $C --frontend $F --platform $P || exit 2
testenv check; result=$?
testenv down --apply --yes
exit $result
```

`down` only after an `up` that worked: when `up` refuses because one is on already, that one is somebody's.

## Tests

`cd tools/testenv && python3 -B -m unittest discover -s tests -p 'test_*.py'`: the real command against
a fake Railway, and the time-limit command and the one-address server for real (needs `node`). After a change to `services.json`, also run `local`.
