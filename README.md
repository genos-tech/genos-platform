# genos-platform

Infrastructure, local orchestration, and documentation for the Genos system.
This repo ships no application code of its own — it's the glue that ties the
service repos together and the home for architecture docs.

The application services live in their own repos:

| Service                                                          | Role                                             |
| ---------------------------------------------------------------- | ------------------------------------------------ |
| [genos-api](https://github.com/genos-tech/genos-api)             | Django + DRF backend, Spotlight AI + OpenSearch  |
| [genos-sockets](https://github.com/genos-tech/genos-sockets)     | Flask Socket.IO real-time messaging              |
| [genos-collab](https://github.com/genos-tech/genos-collab)       | Hocuspocus/Yjs collaborative editing             |
| [genos-frontend](https://github.com/genos-tech/genos-frontend)   | React + Vite web client                          |

## Layout

| Path                        | What it is                                                         |
| --------------------------- | ------------------------------------------------------------------ |
| `docker/docker-compose.yml` | Local dev stack — brings up all services + backing stores          |
| `docker/opensearch/`        | Custom OpenSearch image (ICU + Kuromoji analyzers, multilingual)   |
| `docker/python/`, `react/`, `ingestion/` | Build contexts / Dockerfiles for the compose stack    |
| `infra/tf/`                 | Terraform (WarpStream virtual cluster, schema registry, …)         |
| `infra/deployments/`        | Deployment configs (kafka, minio, warpstream)                      |
| `docs/`                     | Architecture, design, and operations documentation                 |

## Local development

The compose stack expects the service repos checked out alongside this one and
referenced via env vars (`GIT_HOME`, the `IP_*` static addresses, provider keys,
etc.). Copy the example env into `docker/.env`, fill in the values, then:

```bash
# the compose network is external — create it once
docker network create shared-network

cd docker
docker compose up --build
```

This starts:

| Service                 | Port(s)        | Notes                                       |
| ----------------------- | -------------- | ------------------------------------------- |
| frontend (React)        | 3000           |                                             |
| backend (Django + Flask)| 8889, 8890     | genos-api (8890) + genos-sockets (8889)     |
| collab (Hocuspocus)     | 8891           |                                             |
| postgres                | 15432 → 5432   | db `origin`                                 |
| opensearch              | 9200, 9600     | custom multilingual image                   |
| opensearch-dashboards   | 5601           |                                             |
| redis                   | 16379 → 6379   |                                             |

Secrets (VAPID keys, OAuth client secrets, GCP service-account key, provider API
keys) are supplied via `docker/.env` and mounted files — all gitignored. See the
`environment:` block in `docker/docker-compose.yml` for the full list.

## Infrastructure

`infra/tf/` holds the Terraform for the streaming/eventing infra (WarpStream
virtual cluster + schema registry on AWS `ap-southeast-1`). Standard workflow:

```bash
cd infra/tf
terraform init
terraform plan
terraform apply
```

State and `*.tfstate*` files are gitignored — configure a backend before use.

## Documentation

`docs/` is the canonical home for system documentation — architecture and design
(`SPOTLIGHT_ARCHITECTURE.md`, `OPENSEARCH_SYSTEM_OVERVIEW.md`), implementation
histories (the numbered `NN_*_implementation.md` series), and operator runbooks
(`RAILWAY_DEPLOY.md`, `OPENSEARCH_COMMANDS.md`, `HOW_TO_TEST.md`,
`MODEL_SWITCHING.md`, and more).
