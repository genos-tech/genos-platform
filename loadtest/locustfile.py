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
import re
import sys
import time
import urllib.parse
import uuid

import gevent
from gevent.pool import Pool
from locust import HttpUser, constant, constant_pacing, events, task

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import journeys  # noqa: E402
from realboot import RealBoot  # noqa: E402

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
    host = urllib.parse.urlparse(environment.host or "").hostname or ""
    # The scratch stack's own containers are all named genos-loadtest-* (stack.sh, LOADTEST_PG_CONTAINER).
    if host not in ALLOWED_HOSTS and not host.startswith("genos-loadtest-"):
        raise SystemExit(
            f"loadtest: refusing host {environment.host!r}. Only a local scratch stack "
            f"({', '.join(sorted(ALLOWED_HOSTS))}) may be load tested, never production."
        )
    seed = _load_seed()
    if "loadtest" not in seed["db"]["name"]:
        raise SystemExit("loadtest: seed.json does not come from the scratch database")


# MIP-2945: a soak must never silently turn into a 401 test (the seeded tokens expire). When more than
# LOADTEST_MAX_401_PCT (default 1) percent of at least 500 requests return 401, say so and stop the run
# with a non-zero exit code. LOADTEST_MAX_401_PCT=100 switches the guard off.
_AUTH = {"total": 0, "bad": 0, "tripped": False}


@events.request.add_listener
def _watch_401(request_type, name, response=None, exception=None, **_kwargs):
    if request_type not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        return
    _AUTH["total"] += 1
    if getattr(response, "status_code", None) == 401:
        _AUTH["bad"] += 1


@events.init.add_listener
def _start_401_guard(environment, **_kwargs):
    limit = float(os.environ.get("LOADTEST_MAX_401_PCT", "1"))

    def loop():
        while True:
            gevent.sleep(30)
            total, bad = _AUTH["total"], _AUTH["bad"]
            if total >= 500 and bad * 100.0 > limit * total and not _AUTH["tripped"]:
                _AUTH["tripped"] = True
                logging.error(
                    "LOADTEST ABORT: %d of %d requests (%.1f%%) returned 401, over the %.1f%% limit: "
                    "the seeded tokens expired, this run no longer measures the API.",
                    bad, total, 100.0 * bad / total, limit,
                )
                environment.process_exit_code = 3
                if environment.runner is not None:
                    environment.runner.quit()
                return

    gevent.spawn(loop)


class Member(HttpUser):
    """A signed-in team member working in the app: mostly reads, some writes, some search."""

    wait_time = constant(1)
    weight = 10
    # LOADTEST_MEMBERS: a fixed number of these next to other classes (e.g. background load for SearchTyper).
    fixed_count = int(os.environ.get("LOADTEST_MEMBERS", "0"))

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

    # LOADTEST_WS_TICK_S: how often each tab wakes to heartbeat/send (default 5 s; lower it when a tab must send
    # more often than every 5 s).
    wait_time = constant(float(os.environ.get("LOADTEST_WS_TICK_S", "5")))
    weight = 1
    _next = 0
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
        # LOADTEST_WS_ROUND_ROBIN=1: users in seed order (one tab per person until all are used), so a fan-out
        # test has every member of the channel listening; otherwise a random seeded user per tab.
        if os.environ.get("LOADTEST_WS_ROUND_ROBIN"):
            # Interleaved across Locust worker processes (LOADTEST_GEN_PROCESSES), so N tabs are N different people.
            procs = int(os.environ.get("LOADTEST_GEN_PROCESSES", "1"))
            index = getattr(self.environment.runner, "worker_index", 0) or 0
            slot = WebSocketUser._next * procs + index
            self.user = self.seed["users"][slot % len(self.seed["users"])]
            WebSocketUser._next += 1
        else:
            self.user = random.choice(self.seed["users"])
        self.team_id = self.seed["team_id"]
        self.heartbeat_at = time.monotonic()
        self.send_every = float(os.environ.get("LOADTEST_SOCKET_SEND_EVERY_S", "0"))
        # Staggered, so the first sends are spread over one period instead of all landing at once.
        self.last_send = time.monotonic() - random.uniform(0, self.send_every)
        # LOADTEST_WS_CHANNEL=main: every tab sends to the seed's main channel (channel 0, which holds every
        # seeded user), so the fan-out is to all of them; otherwise to the user's first channel.
        if os.environ.get("LOADTEST_WS_CHANNEL") == "main":
            self.channel_id = self.seed["channel_id"]
        else:
            self.channel_id = (self.user.get("channel_ids") or [self.seed["channel_id"]])[0]
        self.clients = []
        # LOADTEST_WS_RECONNECT=1: reconnect like the browser does (genos-frontend useWebSocket.ts: delay 5 s,
        # max 60 s, socket.io's default 0.5 randomization), and report `WS reconnect <ns>`: seconds from the drop
        # to the namespace being connected again (the server's connect handler, with its resync, has run).
        # python-socketio's reconnect loop calls connect() without a wait_timeout, so it gives up on a namespace
        # whose server handler takes over 1 s; the browser's socket.io client waits 20 s. Its jitter is +-N seconds
        # (not +-N %): 2.5 gives the browser's first retry window of 2.5-7.5 s.
        class _Client(socketio.Client):
            def connect(self, *args, wait_timeout=20, **kwargs):
                return super().connect(*args, wait_timeout=wait_timeout, **kwargs)

        reconnect = bool(os.environ.get("LOADTEST_WS_RECONNECT"))
        for ns in ("/", "/v3"):
            sio = _Client(
                reconnection=reconnect,
                reconnection_attempts=100,
                reconnection_delay=5,
                reconnection_delay_max=60,
                randomization_factor=2.5,
            )
            if reconnect:
                self._watch_reconnect(sio, ns)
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

    @staticmethod
    def _watch_reconnect(sio, ns):
        state = {"dropped": None}

        def on_disconnect(*_args):
            state["dropped"] = time.perf_counter()

        def on_connect(*_args):
            if state["dropped"] is not None:
                events.request.fire(
                    request_type="WS",
                    name=f"reconnect {ns}",
                    response_time=(time.perf_counter() - state["dropped"]) * 1000,
                    response_length=0,
                    exception=None,
                    context={},
                )
                state["dropped"] = None

        sio.on("disconnect", on_disconnect, namespace=ns)
        sio.on("connect", on_connect, namespace=ns)

    # corr id -> perf_counter at send, shared by every WebSocketUser in this Locust process, so a
    # listener that is NOT the sender can time send -> receive (the fan-out the milestone asks for).
    SENT: dict = {}

    def _on_created(self, data):
        corr = (data or {}).get("correlation_id")
        sent_at = WebSocketUser.SENT.get(corr)
        if sent_at is not None:
            elapsed_ms = (time.perf_counter() - sent_at) * 1000
        else:
            # Sent by a tab in another Locust process: the text carries the send time (wall clock, same host).
            m = re.search(r"@(\d{13})$", str((data or {}).get("body_text") or ""))
            if not m:
                return
            elapsed_ms = time.time() * 1000 - int(m.group(1))
        events.request.fire(
            request_type="WS",
            name="message.created (send -> a listener)",
            response_time=elapsed_ms,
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
            text = f"ws load test {corr[:8]} @{int(time.time() * 1000)}"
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


class SearchTyper(HttpUser):  # noqa: D101 - docstring below
    """A person typing in Spotlight (MIP-636), as genos-frontend's useSpotlight sends it.

    Each time typing pauses past the debounce (150 ms write + 400 ms), the browser fires TWO searches on one
    abort signal: a keyword pass (`use_vector: false`) and a hybrid pass (`use_vector: true`, which embeds the
    query: here through the fake provider of fake_ai.py, never a paid one). When typing resumes, both are
    aborted (the client closes the connections). Per query this user makes
    LOADTEST_TYPING_PAUSES (default 2) mid-typing pauses whose pair is aborted after 200-600 ms, then a final
    pause whose pair it waits for, and reports one row `JOURNEY search settled -> hybrid results` (what the
    person waits for after the last keystroke, minus the debounce). Then it reads for LOADTEST_TYPING_THINK_S
    (default 8) seconds.

    LOADTEST_TYPING_CACHE_HIT (0..1, default 0): the share of queries taken, with all their prefixes, from a
    small fixed pool (so after the first round their embeddings are cached in the worker and in Redis); the
    rest carry a fresh random word, so every prefix is an embedding miss.
    """

    weight = 1
    fixed_count = int(os.environ.get("LOADTEST_TYPERS", "0"))
    POOL = [f"{a} {b}" for a in SEARCH_WORDS for b in ("report", "plan", "notes", "issue", "review")]

    def wait_time(self):
        return float(os.environ.get("LOADTEST_TYPING_THINK_S", "8")) * random.uniform(0.5, 1.5)

    def on_start(self):
        self.seed = _load_seed()
        user = random.choice(self.seed["users"])
        self.client.headers["Authorization"] = f"Bearer {user['access']}"
        self.team_id = self.seed["team_id"]
        self.pauses = int(os.environ.get("LOADTEST_TYPING_PAUSES", "2"))
        self.hit = float(os.environ.get("LOADTEST_TYPING_CACHE_HIT", "0"))

    def _search(self, query, use_vector, name):
        with self.client.post(
            "/api/v2/search/",
            json={"query": query, "team_id": self.team_id, "use_vector": use_vector, "limit": 20},
            name=name,
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"HTTP {resp.status_code}: {resp.text[:120]}")

    @task
    def type_query(self):
        if random.random() < self.hit:
            final = random.choice(self.POOL)
        else:
            final = f"{random.choice(SEARCH_WORDS)} {uuid.uuid4().hex[:6]}"
        cuts = sorted(random.sample(range(3, len(final)), min(self.pauses, max(0, len(final) - 3))))
        for cut in cuts:
            prefix = final[:cut]
            pair = [
                gevent.spawn(self._search, prefix, False, "POST /search keyword (aborted)"),
                gevent.spawn(self._search, prefix, True, "POST /search hybrid (aborted)"),
            ]
            gevent.sleep(random.uniform(0.2, 0.6))  # the person types on: the browser aborts both
            gevent.killall(pair, block=True)
            gevent.sleep(0.15 * random.randint(1, 4))  # a few more keystrokes before the next pause
        started = time.perf_counter()
        pair = [
            gevent.spawn(self._search, final, False, "POST /search keyword"),
            gevent.spawn(self._search, final, True, "POST /search hybrid"),
        ]
        gevent.joinall(pair)
        events.request.fire(
            request_type="JOURNEY",
            name="search settled -> hybrid results",
            response_time=(time.perf_counter() - started) * 1000,
            response_length=0,
            exception=None,
            context={},
        )


class AgentAsker(HttpUser):
    """One person asking the assistant (MIP-637): POST /api/v2/agent/ask/ and read the NDJSON stream to the end.
    LOCAL ONLY: the scratch API must point its model at fake_ai.py (GEMINI_API_KEY=fake,
    GOOGLE_GEMINI_BASE_URL=http://fake-ai:8080), never at a paid one. Reports `AGENT first event`,
    `AGENT first answer` and `AGENT done` (ms from the POST), and `AGENT error` for a stream that ends in an
    error event or without `done`. LOADTEST_AGENTS sets how many run; LOADTEST_AGENT_THINK_S (default 5) the
    pause between questions."""

    fixed_count = int(os.environ.get("LOADTEST_AGENTS", "0"))
    QUESTIONS = ["what is blocking the release", "summarize my open tasks", "who owns the search work",
                 "what changed in the plan this week", "find the notes about pricing"]

    def wait_time(self):
        return float(os.environ.get("LOADTEST_AGENT_THINK_S", "5")) * random.uniform(0.5, 1.5)

    def on_start(self):
        self.seed = _load_seed()

    def _report(self, name, started, exc=None):
        events.request.fire(request_type="AGENT", name=name, response_time=(time.perf_counter() - started) * 1000,
                            response_length=0, exception=exc, context={})

    @task
    def ask(self):
        started = time.perf_counter()
        first = answer = done = False
        err = None
        # A different seeded user per question: each user has a daily ask limit (20 on the free plan).
        user = random.choice(self.seed["users"])
        try:
            with self.client.post("/api/v2/agent/ask/", headers={"Authorization": f"Bearer {user['access']}"}, json={"query": random.choice(self.QUESTIONS),
                                  "team_id": self.seed["team_id"]}, stream=True, catch_response=True,
                                  name="POST /agent/ask (headers)", timeout=180) as r:
                if r.status_code != 200:
                    r.failure(f"{r.status_code} {r.text[:200]}")
                    self._report("error", started, Exception(f"status {r.status_code}"))
                    return
                r.success()
                for line in r.iter_lines():
                    if not line:
                        continue
                    if not first:
                        first = True
                        self._report("first event", started)
                    ev = json.loads(line)
                    kind = ev.get("type")
                    if kind == "answer_delta" and not answer:
                        answer = True
                        self._report("first answer", started)
                    elif kind == "done":
                        done = True
                    elif kind == "error":
                        err = ev.get("message", "error")[:200]
        except Exception as e:  # noqa: BLE001 - a broken stream is a result here
            err = repr(e)[:200]
        if done and not err:
            self._report("done", started)
        else:
            self._report("error", started, Exception(err or "stream ended without done"))


# LOADTEST_FIXED_<CLASS>=n (e.g. LOADTEST_FIXED_PAGEOPEN=28): run exactly n users of that class, for a fixed mix
# (a soak of page opens, idle tabs and sockets together). Unset classes share the rest by weight.
for _cls in (Member, PageOpen, IdleTab, TokenRenewal, WebSocketUser, SearchTyper, AgentAsker, RealBoot):
    _n = os.environ.get(f"LOADTEST_FIXED_{_cls.__name__.upper()}")
    if _n:
        _cls.fixed_count = int(_n)
