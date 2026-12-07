# Genos — system guide

This repo (`genos-platform`) is the infra + local-orchestration hub for
Genos, which is split across **six repos** under GitHub org `genos-tech`. They
are expected to be checked out as siblings (e.g. `~/git/genos-split/genos-*`).

**Each repo has its own README — read that first for per-repo detail; this file
is the cross-repo map only.**

## The repos

| Repo | Role | Stack |
| --- | --- | --- |
| `genos-api` | REST API, auth, chat/task/note/project data, Spotlight AI + OpenSearch search (`origin`, `origin.search_engine`) | Django 5 + DRF, gunicorn, Python 3.13 |
| `genos-sockets` | Real-time messaging (chat delivery, mentions, reactions); calls genos-api over HTTP forwarding the JWT | Flask + Socket.IO, gevent, `python app.py` (not gunicorn) |
| `genos-collab` | Collaborative BlockNote note editing; persists Yjs docs to Postgres | Node, Hocuspocus/Yjs |
| `genos-frontend` | Web client (chat, tasks, projects, notes) | React 19 + TypeScript + Vite |
| `genos-platform` | This repo — infra + local orchestration (docker-compose, Terraform). No app code. | — |
| `genos-docs` | All system documentation (architecture, runbooks, implementation history). No code. | — |

These were carved from the `chat-app-prototype` monorepo. Monorepo→repo folder
mapping (explains stray `backend_django/` path references — split leftovers):
`backend_django`→api, `backend`→sockets, `backend_collab`→collab,
`frontend`→frontend, `infra`/`docker`→platform, `docs`→genos-docs.

## Run the whole app locally

Full multi-repo dev stack (bind-mounts each sibling repo for hot reload):

```
cd docker
docker compose up -d --build --wait   # --wait fails, naming the container, if one dies; docker/.env is optional (gitignored — secrets)
```

Ports: frontend **3000**, sockets **8889**, api **8890**, collab **8891**,
postgres **15432→5432**, opensearch **9200/9600**, dashboards **5601**,
redis **16379→6379**. DB name `origin`. api/sockets build from
`docker/python-dev.Dockerfile` (deps to system python so the source mount
doesn't shadow a venv). macOS needs `CHOKIDAR_USEPOLLING=true` for Vite reload
(already set). See `RAILWAY_DEPLOY.md` in [genos-docs](https://github.com/genos-tech/genos-docs) for production.

## Frontend env conventions (build-time — Vite bakes `VITE_*` at build)

Authoritative names: `genos-frontend/src/vite-env.d.ts`. Values that must be
exact (each has caused a real 404/blank bug):

- `VITE_API_BASE_URL` = Django host **+ `/api/v2`** (it's the axios baseURL).
- `VITE_DJANGO_URL` = Django host **root** (no `/api/v*`); v3 helpers add `/api/v3/...`.
- `VITE_MEDIA_ROOT_DJANGO` = must **end in `/media`** (API returns bare storage paths).
- `VITE_WS_BASE_URL` = sockets host; `VITE_COLLAB_URL` = collab ws URL.
- **JWT**: collab's `JWT_SECRET` must equal api's `JWT_SECRET_KEY`. Divergence
  breaks cross-service auth. sockets has no JWT key (it forwards tokens to api).
  `COLLAB_INTERNAL_SECRET` (api's body push to collab) is the same on api +
  collab and must differ from the JWT key. `SOCKETS_INTERNAL_SECRET` (api's
  task-comment push to sockets, MIP-1336) is the same on api + sockets and must
  differ from both of those.
