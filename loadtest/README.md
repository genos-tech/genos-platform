# loadtest

Locust load tests for `genos-api`, against a **local scratch stack only** (never production; the Locust
file refuses any other host, and the scratch API has no AI credentials).

```
./stack.sh up && ./stack.sh seed     # scratch API + its own Postgres, seeded
./run.sh baseline 20 5 3m            # name, users, spawn rate, duration -> out/baseline_stats.csv
./stack.sh down
```

Full runbook, scenarios, why Locust, and the first baseline:
[genos-docs `operations/LOAD_TESTING.md`](https://github.com/genos-tech/genos-docs/blob/main/operations/LOAD_TESTING.md).

| File | What |
| --- | --- |
| `stack.sh` | starts/stops the scratch API (gunicorn as in production) and its Postgres; seeds it |
| `seed.py` | run by `stack.sh seed` inside the api container: users, team, project, tasks, channel, search documents, tokens |
| `locustfile.py` | the scenarios: sign-in, task list, open a task, post a chat message, keyword search |
| `run.sh` | runs the scenarios headless in a pinned Locust container |
| `Dockerfile` | `locust==2.47.0` |
