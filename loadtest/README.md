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
| `locustfile.py` | users: `Member` (single endpoints), `PageOpen`, `IdleTab`, `TokenRenewal` (browser journeys), `WebSocketUser`, `SearchTyper` (Spotlight typing with aborted passes), `AgentAsker` (assistant question, reads the stream to the end), `SignIn` |
| `journeys.py` | the requests of a real page load, an idle minute and a token renewal, as data |
| `realboot.py` | user `RealBoot`: the page load the web app sends now (bootstrap first, then bursts), recorded in a browser; reload, simultaneous opens (`LOADTEST_BOOT_SYNC_S`) or first load (`LOADTEST_BOOT_COLD`) |
| `shape_spike.py`, `shape_soak.py` | load shapes, loaded only with `LOADTEST_SHAPE=Spike` / `Soak` |
| `collab-load.mjs`, `collab.sh` | Hocuspocus clients: open N documents with M editors, time connect/sync and propagation |
| `run.sh` | runs Locust headless in a pinned container (`LOADTEST_CLASSES` picks the users) |
| `storm.sh` | reconnect cost of one tab and a storm of 50 / 100 / 200 tabs on the production-sized stack (`WebSocketUser` with `LOADTEST_WS_SINCE_S`), for comparing two code versions (MIP-2734) |
| `layouts.sh` | one gunicorn layout (workers x threads, optional DB delay, recycle limit) end to end: stack up, seed, ramp, with CPU and memory samples (MIP-2732) |
| `fake_ai.py` | fake AI provider: OpenAI and Vertex embeddings, Gemini `generateContent` / `streamGenerateContent` (set latency, answer length, 429 share): search and the assistant run their real code with no paid call |
| `Dockerfile` | `locust==2.47.0` + `python-socketio` |

## Pinning, several stacks, fixed mixes

- **Cores:** `LOADTEST_API_CPUSET`, `LOADTEST_SOCKETS_CPUSET`, `LOADTEST_COLLAB_CPUSET`, `LOADTEST_PG_CPUSET` and
  `LOADTEST_GEN_CPUSET` (load generator) pin each container, so services do not share cores with each other or
  with Locust. Record the host load average with each run: other work on the host still moves the latency numbers.
- **Two stacks side by side:** give each its own container names (`LOADTEST_CONTAINER`, `LOADTEST_PG_CONTAINER`,
  `LOADTEST_SOCKETS_CONTAINER`, `LOADTEST_COLLAB_CONTAINER`, `LOADTEST_REDIS_CONTAINER`,
  `LOADTEST_OPENSEARCH_CONTAINER`), ports, network (`DT_NETWORK`, with `LOADTEST_SKIP_COMPOSE=1`) and
  `LOADTEST_OUT` (where `seed.json` and the results go).
- **Search without AI cost:** start `fake_ai.py` on the network as `fake-ai` and pass
  `LOADTEST_API_EXTRA_ENV="-e EMBEDDING_PROVIDER=openai -e OPENAI_API_KEY=fake -e OPENAI_BASE_URL=http://fake-ai:8080/v1"`;
  seed with `LOADTEST_SEED_VECTORS=1 LOADTEST_SEARCH_DOCS=20000`.
- **Fixed mix** (a soak): `LOADTEST_FIXED_PAGEOPEN=28 LOADTEST_FIXED_IDLETAB=50 LOADTEST_FIXED_WEBSOCKETUSER=100`.
- **Long soak (more than 8 h):** `LOADTEST_TOKEN_MINUTES=1800 loadtest/stack.sh up` (default 480) before `seed`.
  `run.sh` reads the planned duration and refuses to start when a seeded token expires before the end
  (`check_tokens.py`; `LOADTEST_SKIP_TOKEN_CHECK=1` skips it). During the run Locust stops with exit code 3 and
  an `LOADTEST ABORT` log line when more than 1% of requests return 401 (`LOADTEST_MAX_401_PCT`, 100 = off).
  The api container keeps `LOADTEST_LOG_MAX_SIZE` x `LOADTEST_LOG_MAX_FILE` of log (50m x 40 = 2 GB, enough for 12 h).
- **Browser-like reconnect:** `LOADTEST_WS_RECONNECT=1` reconnects with the frontend's delays and reports
  `WS reconnect /` and `/v3` (drop to connected again).
- `LOADTEST_GEN_PROCESSES` runs Locust with several processes; `LOADTEST_RESET_STATS=1` drops the ramp from the stats.
