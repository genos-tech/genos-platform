# infra/deployments

Kubernetes / Kafka Connect experiments from 2025-08: MinIO, a self-hosted Kafka
+ Debezium pipeline (`kafka/`), and the same pipeline on WarpStream
(`warpstream/`). Nothing in production uses these files, and nothing else in
the workspace references them. Production runs on Railway; see genos-docs
`operations/RAILWAY_DEPLOY.md`.

The scripts are runbooks to copy from line by line, not something to run
end to end.

## Credentials

No credential is kept in these files. The scripts read them from the
environment and pass them in at install time:

| Variable | Used for | Where it's read |
| --- | --- | --- |
| `WARPSTREAM_API_KEY` | WarpStream account API (`aks_…`): create virtual clusters, list and delete topics | `warpstream/*.sh`, `kafka/kafka_setup.sh` |
| `WARPSTREAM_AGENT_KEY` | Agent key for the virtual cluster | `helm … --set config.agentKey` |
| `WARPSTREAM_VIRTUAL_CLUSTER_ID` | Virtual cluster the agents join (`vci_…`) | `helm … --set config.virtualClusterID` |
| `MINIO_ROOT_USER` | MinIO access key. Must match `MINIO_ACCESS_KEY` in `minio/minio-sts.yaml` | aws CLI exports, agent `extraEnv`, S3 sink connectors |
| `MINIO_ROOT_PASSWORD` | MinIO secret key | `minio-secret` (created by the setup scripts), aws CLI exports, agent `extraEnv`, S3 sink connectors |
| `PG_PASSWORD` | Postgres password for the Debezium source connectors | Debezium connector JSON |

The connector JSON files carry `${PG_PASSWORD}`, `${MINIO_ROOT_USER}` and
`${MINIO_ROOT_PASSWORD}` placeholders. The scripts post them through
`envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD'`. Keep that
variable list: the files also contain Java class names such as
`ReplaceField$Value`, which a bare `envsubst` would blank.

`minio/minio-secret.yaml` is an empty template. The setup scripts create the
secret from `$MINIO_ROOT_PASSWORD` instead of applying the file.

## History

Until MIP-720 these files carried three WarpStream account keys, an agent key
and MinIO's default credentials as literals. Removing them from the tree does
not remove them from git history. Treat every key that was ever committed here
as exposed: revoke it in the WarpStream console rather than reuse it.
