// PLAN ONLY. NEVER APPLY THIS FILE (MIP-3451).
//
// It describes the three services that hold data, so they can be rebuilt after a disaster and so the
// daily railway-plan run reports it when somebody changes them. It is a separate partial because a
// partial that has been applied owns its services, and then leaving one out of the file DELETES it.
// A partial that was never applied owns nothing: shown on a scratch project, see README.md.
//
// plan-only.mjs makes every other command than `railway config plan` fail on this file.
// Needs Railway CLI 5.91.2 or newer: 5.71.0 refuses a database's `volume`.
//
//   railway config plan --file .railway/data.ts      # from the repo root
//
// The plan does NOT see everything about a database: README.md lists what it misses.
import "./cli-path.mjs";
import "./plan-only.mjs";
import { database, defineRailway, github, preserve, project, service, volume } from "railway/iac";

export const partial = "data";

export default defineRailway(() => {
  const region = "asia-southeast1-eqsg3a";
  // The same settings on all three volumes.
  const disk = { region, sizeMB: 5000, allowOnlineResize: true, alerts: { usage: { "80": {}, "95": {}, "100": {} } } };

  // Volume `postgres-volume`. The image name was read from production on 2026-12-23 (`railway status`);
  // the plan only confirms "Postgres 18", so a later change of image is not reported.
  const postgres = database("Postgres", "postgres", {
    image: "ghcr.io/railwayapp-templates/postgres-ssl:18",
    output: "DATABASE_URL",
    defaultMountPath: "/var/lib/postgresql/data",
    region,
    volume: { ...disk, backupSchedules: ["DAILY", "WEEKLY"] },
  });
  postgres.deploy = { ...postgres.deploy, limitOverride: { containers: { cpu: 1, memoryBytes: 1000000000 } } };
  postgres.networking = { privateNetworkEndpoint: "postgres" };

  // Volume `redis-volume`, no backups. The image name was read from production on 2026-12-23; the plan
  // only confirms "Redis 8", so a later change of image is not reported.
  const redis = database("Redis", "redis", {
    image: "redis:8.2.9",
    output: "REDIS_URL",
    defaultMountPath: "/data",
    region,
    volume: disk,
  });
  redis.deploy = {
    ...redis.deploy,
    limitOverride: { containers: { cpu: 1, memoryBytes: 1000000000 } },
    // Railway's own template command. The two names are variables of the service, not values.
    startCommand: '/bin/sh -c "rm -rf $RAILWAY_VOLUME_MOUNT_PATH/lost+found/ && exec docker-entrypoint.sh redis-server --requirepass $REDIS_PASSWORD --save 60 1 --dir $RAILWAY_VOLUME_MOUNT_PATH"',
  };
  redis.networking = { privateNetworkEndpoint: "redis" };

  // No backups: the index is rebuilt from Postgres.
  const opensearchVolume = volume("opensearch-volume", disk);
  const opensearch = service("opensearch", {
    source: github("genos-tech/genos-platform", { branch: "main", checkSuites: false }),
    // The watch path keeps a merge here from redeploying search, about 96 s without it (MIP-939).
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "/docker/opensearch/Dockerfile", watchPatterns: ["/docker/opensearch/**"] },
    replicas: { [region]: 1 },
    deploy: { limitOverride: { containers: { cpu: 0.5, memoryBytes: 4000000000 } } },
    volumeMounts: { "/usr/share/opensearch/data": opensearchVolume },
    // None of these is a reference (genos-docs operations/RAILWAY_DEPLOY.md sets each as a plain value).
    env: { OPENSEARCH_APP_PASSWORD: preserve(), OPENSEARCH_JAVA_OPTS: preserve(), OPENSEARCH_TLS_CA: preserve(), OPENSEARCH_TLS_CERT: preserve(), OPENSEARCH_TLS_KEY: preserve(), "bootstrap.memory_lock": preserve(), "cluster.name": preserve(), "discovery.type": preserve(), "node.name": preserve() },
  });

  return project("genos", { resources: [postgres, redis, opensearchVolume, opensearch] });
});
