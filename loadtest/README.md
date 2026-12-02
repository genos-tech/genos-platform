# loadtest

Locust load tests for `genos-api`, `genos-sockets` and `genos-collab`, against a **local scratch stack only**
(never production; the Locust file and the collab client refuse any other host, and the scratch API has no AI
credentials).

```
LOADTEST_REALTIME=1 ./stack.sh up     # API 1 vCPU / 1 GB + sockets + collab 0.5 vCPU / 500 MB, own Postgres
LOADTEST_USERS=100 LOADTEST_TASKS=3000 LOADTEST_CHANNELS=20 LOADTEST_MESSAGES=200 ./stack.sh seed
LOADTEST_CLASSES=PageOpen ./run.sh open 20 5 3m        # name, users, spawn rate, duration
./collab.sh --docs 20 --editors 2 --size 10240 --edit-every 2000 --hold 60
./stack.sh stats                      # CPU / memory of each container
./stack.sh down
```

Runbook, why Locust, what each user class sends, and the numbers:
[genos-docs `operations/LOAD_TESTING.md`](https://github.com/genos-tech/genos-docs/blob/main/operations/LOAD_TESTING.md).

| File | What |
| --- | --- |
| `stack.sh` | starts/stops the scratch stack (gunicorn as in production, capped like Railway; with `LOADTEST_REALTIME=1` also sockets and collab); seeds it |
| `seed.py` | run by `stack.sh seed`: users, team, project, tasks, channels with message history, search documents, tokens |
| `locustfile.py` | users: `Member` (single endpoints), `PageOpen`, `IdleTab`, `TokenRenewal` (browser journeys), `WebSocketUser`, `SignIn` |
| `journeys.py` | the requests of a real page load, an idle minute and a token renewal, as data |
| `shape_spike.py`, `shape_soak.py` | load shapes, loaded only with `LOADTEST_SHAPE=Spike` / `Soak` |
| `collab-load.mjs`, `collab.sh` | Hocuspocus clients: open N documents with M editors, time connect/sync and propagation |
| `run.sh` | runs Locust headless in a pinned container (`LOADTEST_CLASSES` picks the users) |
| `storm.sh` | reconnect cost of one tab and a storm of 50 / 100 / 200 tabs on the production-sized stack (`WebSocketUser` with `LOADTEST_WS_SINCE_S`), for comparing two code versions (MIP-2734) |
| `layouts.sh` | one gunicorn layout (workers x threads, optional DB delay, recycle limit) end to end: stack up, seed, ramp, with CPU and memory samples (MIP-2732) |
| `Dockerfile` | `locust==2.47.0` + `python-socketio` |
