# Docker Engine for long-running stacks on Linux

Docker Desktop on Linux runs as part of the graphical login: when that session ends or restarts, every
container stops with it. A Docker Engine installed as a system service does not depend on a login, so
stacks that have to stay up (agents' test stacks, a phone test server) belong on the Engine.

A machine with both has two separate daemons, with their own containers, images, volumes and networks:

| Context | Daemon | Stops with the graphical session |
| --- | --- | --- |
| `desktop-linux` | Docker Desktop (a virtual machine) | yes |
| `default` | Docker Engine (system service) | no |

## Choosing the daemon

Set `DOCKER_CONTEXT=default` in the environment of the process. `docker` and `docker compose` follow it,
and `--context desktop-linux` on one command still reaches Docker Desktop.

Do not use `docker context use` for this. It changes the daemon for processes that are already running,
which then lose sight of their containers, and Docker Desktop sets the current context back to its own
each time it starts.

**Claude Code background agents** take their environment from the background service, not from the shell
that starts them, so `DOCKER_CONTEXT=default claude --bg …` has no effect. Put it in the session's
settings, which also survives a restart of the session:

```bash
claude --bg --settings '{"env":{"DOCKER_CONTEXT":"default"}}' …      # this agent only
```

or, once nothing is left on Docker Desktop, in `~/.claude/settings.json` (`"env": {"DOCKER_CONTEXT":
"default"}`), which reaches every session however it is started.

While both daemons run stacks, they share the host's ports. Start the Engine's shared services on other
ports, and give every process that runs `docker compose` against them the same values, or compose
recreates them on the default ports:

```bash
export DOCKER_CONTEXT=default REDIS_HOST_PORT=26379 OPENSEARCH_HOST_PORT=29200 OPENSEARCH_PERF_HOST_PORT=29600
docker compose up -d --wait redis opensearch
docker compose --profile test up -d --wait pg-test
```

`dt.sh` needs no ports: it reaches the services by name on the compose network.

## What differs on the Engine

- **Files written into a bind mount belong to root.** Docker Desktop maps them to your user; the Engine
  does not. `dt.sh` therefore runs as your uid there (`DT_AS_ROOT=1` to override). In a compose stack,
  mount source read-only where you can. A nested volume such as `/app/node_modules` leaves an empty
  folder owned by root in the checkout: `rmdir` it before running `npm ci` on the host. To remove other
  root-owned files without `sudo`, delete them from a container that mounts the folder.
- **`host.docker.internal` is not defined.** Add `--add-host=host.docker.internal:host-gateway` (compose:
  `extra_hosts`). It points at the Docker bridge, so a service on the host must listen there, not only on
  `127.0.0.1`.
- **Published ports.** Without an address, a port is published on every interface, and Docker's own
  firewall rules apply to it, not those of a host firewall such as `ufw`. Publish on `127.0.0.1` unless
  another device must reach it. The compose file here does (`DEV_BIND_ADDR`).
- **No memory or CPU ceiling.** Docker Desktop's virtual machine caps all containers together; on the
  Engine a container may use the whole host. Give a heavy one a limit (`--memory`, `mem_limit`).
- **Images and volumes are separate.** Build on the Engine, or copy an image:
  `docker --context desktop-linux save IMAGE | docker --context default load`.
- **Clean up by name.** The Engine may hold other people's older images and volumes: no
  `docker system prune -a` and no `docker volume prune -a`. `docker image prune` (untagged images only)
  and `docker builder prune` are fine. `docker compose down` when a stack is done also frees its network.
- **Restarts.** A restart of the Docker service (for example when its packages are upgraded) stops the
  containers. After that, or after a reboot, start the services again.

## Moving from Docker Desktop to the Engine

Pick a moment when the only containers running in Docker Desktop are the shared services and the stacks to
be moved, and tell whoever uses those stacks. `docker --context desktop-linux ps` shows it. Nothing below
deletes anything in Docker Desktop, so it stays the way back.

Run the commands in `genos-platform/docker`, up to date with `main`.

1. **Images**, before the window, to keep it short: for each image a stack needs and the Engine lacks,
   `docker --context desktop-linux save IMAGE | docker --context default load`.
2. **Stop** what moves: `docker --context desktop-linux compose -p PROJECT stop`, and
   `docker --context desktop-linux stop genos-opensearch genos-redis genos-pg-test`.
3. **Databases in RAM** (`tmpfs`) are lost on stop. For a stack whose data must survive, dump before
   stopping (`docker exec CONTAINER pg_dump -U postgres -Fc origin > stack.dump`), and after step 5 start
   only its database, `pg_restore --clean --if-exists -U postgres -d origin` the dump into it, then start
   the rest. `genos-pg-test` and Redis hold nothing worth keeping.
4. **Volumes**, with their containers stopped. `VOLUME` is `PROJECT_NAME`, as
   `docker --context desktop-linux volume ls` shows it (the shared search index is
   `docker_opensearch-data`: project `docker`, name `opensearch-data`; replace the Engine's empty one only
   while its container is stopped).

   ```bash
   docker --context default volume create \
     --label com.docker.compose.project=PROJECT --label com.docker.compose.volume=NAME VOLUME
   docker --context desktop-linux run --rm --network none -v VOLUME:/from:ro postgres:18-trixie \
     tar -C /from --numeric-owner -cf - . |
   docker --context default run --rm -i --network none -v VOLUME:/to postgres:18-trixie \
     tar -C /to --numeric-owner -xpf -
   ```

5. **Start** on the Engine. The shared services, now on their usual ports (from a shell without the
   `…_HOST_PORT` variables): `DOCKER_CONTEXT=default docker compose up -d --wait redis opensearch` and
   `DOCKER_CONTEXT=default docker compose --profile test up -d --wait pg-test`. Each other stack with its
   owner's usual start command and `DOCKER_CONTEXT=default`, so ports and addresses stay the same.
6. **Make it the rule:** `DOCKER_CONTEXT=default` in `~/.claude/settings.json`, without the `…_HOST_PORT`
   variables, and take the per-agent `--settings` flag out of whatever starts agents. Scripts that run
   `docker` over SSH need the variable too.

### Check

- `docker --context default ps` shows every service healthy, and each stack answers at the address it had.
- A container belongs to the system, not to the login:
  `cat /proc/$(docker --context default inspect -f '{{.State.Pid}}' CONTAINER)/cgroup` starts with
  `0::/system.slice/`.

### Go back

`docker --context default compose -p PROJECT stop`, then `docker --context desktop-linux compose -p PROJECT
start`, and remove the setting of step 6. Docker Desktop still has the containers and the data from before
the move; what was written on the Engine since stays on the Engine (copy it back with step 4, the two
contexts swapped).
