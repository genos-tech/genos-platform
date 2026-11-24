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
import os
import random
import urllib.parse
import uuid

from locust import HttpUser, constant, events, task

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
