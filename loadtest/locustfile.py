"""Locust scenarios for the Genos API (MIP-632). LOCAL / SCRATCH STACKS ONLY.

Run through `loadtest/run.sh` (see genos-docs operations/LOAD_TESTING.md). The scenarios:

  signin    POST /api/v2/user/signin/                 real credentials, one dedicated user, paced under
                                                      the sign-in throttle (20/min per IP)
  tasklist  GET  /api/v2/task/getTeamTasks/           the task list a person opens first
  opentask  GET  /api/v2/task/getTask/                open one task (the most frequent task call)
  chat      POST /api/v3/channels/<id>/messages/      post a message (+ the delta read that follows it)
  search    POST /api/v2/search/ use_vector=false     keyword lane only: NO AI call, no credits

Everything except sign-in uses the access tokens that `stack.sh seed` minted (out/seed.json), because
sign-in is throttled per IP and a load test must measure the endpoints, not the throttle.

Safety: the host must be a local scratch stack (see ALLOWED_HOSTS). There is deliberately no override:
a load test on production is out (writes need the owner's go, and one user's data is not a test bed).
The agent endpoints (/agent/ask) are not scripted at all: every call spends AI credits.
"""

import json
import logging
import os
import random
import sys
import time
import urllib.parse
import uuid

import gevent
from gevent.pool import Pool
from locust import HttpUser, constant, constant_pacing, events, task

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import journeys  # noqa: E402

SEED = os.environ.get("LOADTEST_SEED", "/loadtest/out/seed.json")
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "genos-loadtest-pg", "host.docker.internal"}
SEARCH_WEIGHT = int(os.environ.get("LOADTEST_SEARCH_WEIGHT", "2"))
SEARCH_WORDS = [
    "invoice",
    "login",
    "export",
    "dashboard",
    "migration",
    "webhook",
    "billing",
    "task",
]


def _load_seed():
    with open(SEED) as fh:
        return json.load(fh)


@events.init.add_listener
def _refuse_non_local(environment, **_kwargs):
    host = urllib.parse.urlparse(environment.host or "").hostname
    if host not in ALLOWED_HOSTS:
        raise SystemExit(
            f"loadtest: refusing host {environment.host!r}. Only a local scratch stack "
            f"({', '.join(sorted(ALLOWED_HOSTS))}) may be load tested, never production."
        )
    seed = _load_seed()
    if "loadtest" not in seed["db"]["name"]:
        raise SystemExit("loadtest: seed.json does not come from the scratch database")


class Member(HttpUser):
    """A signed-in team member working in the app: mostly reads, some writes, some search."""

    wait_time = constant(1)
    weight = 10

    def on_start(self):
        self.seed = _load_seed()
        user = random.choice(self.seed["users"])
        self.client.headers["Authorization"] = f"Bearer {user['access']}"
        self.team_id = self.seed["team_id"]
        self.project_id = self.seed["project_id"]
        self.channel_id = self.seed["channel_id"]

    def _ok(self, resp, expect=(200,)):
        if resp.status_code in expect:
            resp.success()
        else:
            resp.failure(f"HTTP {resp.status_code}: {resp.text[:120]}")

    @task(3)
    def tasklist(self):
        with self.client.get(
            "/api/v2/task/getTeamTasks/",
            params={"team_id": self.team_id},
            name="GET /task/getTeamTasks",
            catch_response=True,
        ) as resp:
            self._ok(resp)

    @task(5)
    def opentask(self):
        task_id = random.choice(self.seed["task_ids"])
        with self.client.get(
            "/api/v2/task/getTask/",
            params={"team_id": self.team_id, "project_id": self.project_id, "task_id": task_id},
            name="GET /task/getTask",
            catch_response=True,
        ) as resp:
            self._ok(resp)

    @task(2)
    def chat(self):
        text = f"load test message {uuid.uuid4().hex[:8]}"
        body = {
            "body": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
            "body_text": text,
            "correlation_id": str(uuid.uuid4()),
        }
        with self.client.post(
            f"/api/v3/channels/{self.channel_id}/messages/",
            json=body,
            name="POST /channels/:id/messages",
            catch_response=True,
        ) as resp:
            self._ok(resp, expect=(200, 201))
        with self.client.get(
            f"/api/v3/channels/{self.channel_id}/messages/",
            name="GET /channels/:id/messages",
            catch_response=True,
        ) as resp:
            self._ok(resp)

    @task(SEARCH_WEIGHT)
    def search(self):
        query = random.choice(SEARCH_WORDS)
        with self.client.post(
            "/api/v2/search/",
            json={"query": query, "team_id": self.team_id, "use_vector": False, "limit": 20},
            name="POST /search (keyword only)",
            catch_response=True,
        ) as resp:
            self._ok(resp)


class _Journey:
    """Shared helpers for users that replay a browser journey (MIP-2736)."""

    def _ctx(self, user):
        return {
            "team_id": self.seed["team_id"],
            "project_id": self.seed["project_id"],
            "user_id": user["user_id"],
        }

    def _fire(self, entry, ctx, extra=None):
        method, path, params, name = entry
        path = path.format(**{**ctx, **(extra or {})})
        with self.client.request(
            method,
            path,
            params=journeys.fill(params, ctx),
            name=name,
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 201, 204):
                resp.success()
            else:
                resp.failure(f"HTTP {resp.status_code}: {resp.text[:120]}")

    def _run(self, entries, ctx, label, extra_for=None):
        """The entries, `journeys.PARALLEL` at a time like the browser, and one JOURNEY row with
        the time until the last one finished (what a person waits for)."""
        started = time.perf_counter()
        pool = Pool(journeys.PARALLEL)
        greens = [
            pool.spawn(self._fire, e, ctx, (extra_for(e) if extra_for else None)) for e in entries
        ]
        gevent.joinall(greens)
        elapsed_ms = (time.perf_counter() - started) * 1000
        failed = [g for g in greens if g.exception is not None]
        events.request.fire(
            request_type="JOURNEY",
            name=label,
            response_time=elapsed_ms,
            response_length=len(entries),
            exception=failed[0].exception if failed else None,
            context={},
        )


class PageOpen(_Journey, HttpUser):
    """A person opening the app: the requests of a real page load, and when the last returns.

    `LOADTEST_ROUTE` = tasks (default) or chat decides the extra requests of that landing route.
    A browser reload is not a fresh sign-in: the access token is the seeded one."""

    wait_time = constant_pacing(float(os.environ.get("LOADTEST_OPEN_EVERY_S", "20")))
    weight = 1  # run.sh picks the classes by name (LOADTEST_CLASSES); the default is Member SignIn

    def on_start(self):
        self.seed = _load_seed()
        self.user = random.choice(self.seed["users"])
        self.client.headers["Authorization"] = f"Bearer {self.user['access']}"
        self.route = os.environ.get("LOADTEST_ROUTE", "tasks")

    @task
    def open_app(self):
        ctx = self._ctx(self.user)
        entries = list(journeys.BOOT)
        label = f"JOURNEY open app ({self.route})"
        if self.route == "tasks":
            entries += journeys.TASKS_ROUTE
        else:
            channels = self.user["channel_ids"][: journeys.CHAT_WARM_CHANNELS]
            for cid in channels:
                for e in journeys.CHAT_SYNC:
                    entries.append((e[0], e[1].replace("{channel_id}", cid), e[2], e[3]))
        self._run(entries, ctx, label)


class IdleTab(_Journey, HttpUser):
    """A tab left open: what an idle minute costs (the /changes/ refresher, runtime-config, heartbeat)."""

    wait_time = constant(15)
    weight = 1

    def on_start(self):
        self.seed = _load_seed()
        self.user = random.choice(self.seed["users"])
        self.client.headers["Authorization"] = f"Bearer {self.user['access']}"
        self.tick = 0

    @task
    def minute(self):
        ctx = self._ctx(self.user)
        self.tick += 1
        # 15 s steps: heartbeat every 3rd (45 s), /changes/ + runtime-config every 4th (60 s).
        if self.tick % 3 == 0:
            self._fire(journeys.IDLE_HEARTBEAT, ctx)
        if self.tick % 4 == 0:
            self._fire(journeys.IDLE_CHANGES, ctx)
            self._fire(journeys.IDLE_RUNTIME, ctx)


class TokenRenewal(_Journey, HttpUser):
    """What each open tab re-runs when its access token renews (every 30 min today, MIP-2719)."""

    wait_time = constant_pacing(float(os.environ.get("LOADTEST_RENEW_EVERY_S", "60")))
    weight = 1

    def on_start(self):
        self.seed = _load_seed()
        self.user = random.choice(self.seed["users"])
        self.client.headers["Authorization"] = f"Bearer {self.user['access']}"

    @task
    def renew(self):
        self._run(journeys.TOKEN_RENEWAL, self._ctx(self.user), "JOURNEY token renewal")


class SignIn(HttpUser):
    """Real sign-ins, one every 4 s (15/min): under the 20/min per-IP burst throttle on purpose.
    A 429 here is reported as a failure, so a throttle change shows up in the numbers."""

    wait_time = constant(4)
    weight = 1
    fixed_count = 1

    @task
    def signin(self):
        seed = _load_seed()
        user = random.choice(seed["users"])
        with self.client.post(
            "/api/v2/user/signin/",
            json={"email": user["email"], "password": seed["password"]},
            name="POST /user/signin",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200 and "access" in resp.text:
                resp.success()
            else:
                resp.failure(f"HTTP {resp.status_code}: {resp.text[:120]}")


class WebSocketUser(_Journey, HttpUser):
    """A person's open tab, on the realtime side (MIP-2736): both Socket.IO namespaces, the 60 s socket
    heartbeat, and (with `LOADTEST_SOCKET_SEND_EVERY_S`) a chat message sent over the socket.

    Needs the stack started with LOADTEST_REALTIME=1; host from LOADTEST_SOCKETS_URL (default
    http://genos-loadtest-pg:18889). It reports through Locust's own tables:
      * `WS connect /` and `WS connect /v3`: time until the connection is up (the server does 3 API
        calls on each, and a `since` reconnect replays 2 per channel);
      * `WS message.send ack`: send -> ack from the server (the server calls the API to write it);
      * `WS message.created (send -> a listener)`: one row per listener that receives it, timed from
        the send (every user in the channel counts, so 100 users in one channel is 100 listeners);
    and each user's connection count shows in the stats as the user count. Memory per socket is not
    visible here: read it from `stack.sh stats` at each step of a ramp.
    """

    wait_time = constant(5)
    weight = 1
    # Not `host`: Locust overwrites that with --host (the API) on every instance.
    sockets_url = os.environ.get("LOADTEST_SOCKETS_URL", "http://genos-loadtest-pg:18889")

    @staticmethod
    def _since_query() -> str:
        """`&since=<ISO instant>` for a reconnect (LOADTEST_WS_SINCE_S seconds ago), else nothing."""
        raw = os.environ.get("LOADTEST_WS_SINCE_S", "")
        if raw == "":
            return ""
        from datetime import datetime, timedelta, timezone  # noqa: PLC0415

        at = datetime.now(timezone.utc) - timedelta(seconds=float(raw))
        return "&since=" + urllib.parse.quote(at.isoformat())

    def on_start(self):
        import socketio  # noqa: PLC0415 - only this class needs it

        self.seed = _load_seed()
        self.user = random.choice(self.seed["users"])
        self.team_id = self.seed["team_id"]
        self.heartbeat_at = time.monotonic()
        self.send_every = float(os.environ.get("LOADTEST_SOCKET_SEND_EVERY_S", "0"))
        self.last_send = time.monotonic()
        self.channel_id = (self.user.get("channel_ids") or [self.seed["channel_id"]])[0]
        self.clients = []
        for ns in ("/", "/v3"):
            sio = socketio.Client(reconnection=False)
            started = time.perf_counter()
            exc = None
            try:
                sio.connect(
                    # The `userId` / `teamId` query and the raw token header, as the web client sends them.
                    # With LOADTEST_WS_SINCE_S set, a `since` as the web client sends on a RECONNECT (that many
                    # seconds ago; 0 = now, i.e. nothing missed): the server then replays 2 calls per channel.
                    f"{self.sockets_url}/?userId={self.user['user_id']}&teamId={self.team_id}{self._since_query()}",
                    namespaces=[ns],
                    # The sockets service checks the Origin like a browser's (stack.sh allows this client's own).
                    headers={"Authorization": self.user["access"]},
                    socketio_path="socket.io",
                    transports=["websocket"],
                    wait_timeout=20,
                )
            except Exception as e:  # noqa: BLE001 - reported to Locust below
                exc = e
                logging.getLogger("loadtest").warning("WS connect %s -> %s failed: %r", ns, self.sockets_url, e)
            events.request.fire(
                request_type="WS",
                name=f"connect {ns}",
                response_time=(time.perf_counter() - started) * 1000,
                response_length=0,
                exception=exc,
                context={},
            )
            if exc is None:
                if ns == "/v3":
                    sio.on("message.created", self._on_created, namespace="/v3")
                self.clients.append((ns, sio))

    # corr id -> perf_counter at send, shared by every WebSocketUser in this Locust process, so a
    # listener that is NOT the sender can time send -> receive (the fan-out the milestone asks for).
    SENT: dict = {}

    def _on_created(self, data):
        corr = (data or {}).get("correlation_id")
        sent_at = WebSocketUser.SENT.get(corr)
        if sent_at is not None:
            events.request.fire(
                request_type="WS",
                name="message.created (send -> a listener)",
                response_time=(time.perf_counter() - sent_at) * 1000,
                response_length=0,
                exception=None,
                context={},
            )

    @task
    def tick(self):
        now = time.monotonic()
        v3 = next((c for ns, c in self.clients if ns == "/v3"), None)
        if now - self.heartbeat_at >= 60:
            self.heartbeat_at = now
            for ns, sio in self.clients:
                try:
                    sio.emit("heartbeat", {}, namespace=ns)
                except Exception:  # noqa: BLE001
                    pass
        if v3 is not None and self.send_every > 0 and now - self.last_send >= self.send_every:
            self.last_send = now
            corr = str(uuid.uuid4())
            text = f"ws load test {corr[:8]}"
            now_pc = time.perf_counter()
            WebSocketUser.SENT[corr] = now_pc
            for old in [k for k, t in WebSocketUser.SENT.items() if now_pc - t > 60]:
                WebSocketUser.SENT.pop(old, None)
            started = time.perf_counter()
            exc = None
            try:
                ack = v3.call(
                    "message.send",
                    {
                        "channel_id": self.channel_id,
                        "body": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
                        "body_text": text,
                        "correlation_id": corr,
                    },
                    namespace="/v3",
                    timeout=20,
                )
                if isinstance(ack, dict) and ack.get("ok") is False:
                    exc = RuntimeError(f"ack error {str(ack.get('error'))[:80]}")
            except Exception as e:  # noqa: BLE001
                exc = e
            events.request.fire(
                request_type="WS",
                name="message.send ack",
                response_time=(time.perf_counter() - started) * 1000,
                response_length=0,
                exception=exc,
                context={},
            )

    def on_stop(self):
        for _ns, sio in self.clients:
            try:
                sio.disconnect()
            except Exception:  # noqa: BLE001
                pass
