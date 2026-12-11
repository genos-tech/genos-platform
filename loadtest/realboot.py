"""A page load as the web app sends it (recorded 2026-12-11 with a real browser, /workspace/tasks): the
bootstrap call first, then the rest in two bursts, all at once (the browser reaches the API over HTTP/2, so
there is no six-at-a-time cap). `PageOpen` in `journeys.py` replays an older, longer page load.

  RealBoot   one person reloading the app (warm: delta reads), every LOADTEST_OPEN_EVERY_S=20 seconds.
             LOADTEST_BOOT_SYNC_S=30   every user opens at the same moment, every 30 s (a burst).
             LOADTEST_BOOT_COLD=1      the first-ever load's reads (full task list and member list).
             LOADTEST_BOOT_ONE_CHANNELS=1  ask for the channel list once (the recording asked twice).

It reports one `JOURNEY real boot` row: the time until the last response of the load.
"""

import json
import os
import random
import time
from datetime import datetime, timedelta, timezone

from gevent.pool import Group
from locust import HttpUser, constant_pacing, events, task

SEED = os.environ.get("LOADTEST_SEED", "/loadtest/out/seed.json")
COLD = bool(os.environ.get("LOADTEST_BOOT_COLD"))
ONE_CHANNELS = bool(os.environ.get("LOADTEST_BOOT_ONE_CHANNELS"))
SYNC_S = float(os.environ.get("LOADTEST_BOOT_SYNC_S", "0"))
EVERY_S = float(os.environ.get("LOADTEST_OPEN_EVERY_S", "20"))
LOADED = "Open,WIP,Blocked,Pending"
ALL_STATUSES = "Open,WIP,Blocked,Pending,Closed,Rejected"


def stages(team, user, project, since):
    """The requests of one load, as lists that are each sent at once, one list after the other."""
    delta = {} if COLD else {"since": since}
    today = datetime.now(timezone.utc).date()
    by_team = {"team_id": team}
    by_project = {"project_id": project}
    channels = (
        "GET",
        "/api/v3/channels/",
        {"team_id": team, "include_archived": "true", "limit": "200"},
    )
    leave = [("DELETE", "/api/v2/user/presence/heartbeat/", {})]
    boot = [("GET", "/api/v2/bootstrap/", {"team_id": team, "project_id": project})]
    shell = [
        channels,
        ("GET", "/api/v2/sprint/list/", by_project),
        ("GET", "/api/v2/team-emoji/", by_team),
        ("POST", "/api/v2/user/presence/heartbeat/", {}),
        ("GET", "/api/v2/milestone/list/", {**by_project, "statuses": ALL_STATUSES}),
        ("GET", "/api/v2/mention-group/", {**by_team, "include": "lockPlace"}),
        ("GET", "/api/v2/changes/", {**by_team, **by_project}),
        ("GET", "/api/v3/activities/", {**by_team, "read_state": "1", **delta}),
        ("GET", "/api/v2/inbox/", {**by_team, "user_id": user, "limit": "200", **delta}),
        (
            "GET",
            "/api/v2/todo/groups/",
            {
                **by_team,
                "from": str(today - timedelta(days=14)),
                "to": str(today - timedelta(days=7)),
            },
        ),
        (
            "GET",
            "/api/v2/project/projects/",
            {**by_team, "attendee_id": user, "include_archived": "true"},
        ),
        (
            "GET",
            "/api/v2/team/getTeamMembers/",
            {**by_team, "team_name": "", "user_id": user, "limit": "200", **delta},
        ),
        (
            "GET",
            "/api/v2/task/getProjectTasks/",
            {**by_team, **by_project, "statuses": LOADED, **delta},
        ),
    ]
    task_view = [
        ("GET", "/api/v2/milestone/folder/list/", by_project),
        ("GET", "/api/v2/task/recent/", by_team),
        ("GET", "/api/v2/project/tag/", {**by_team, **by_project}),
        ("GET", "/api/v2/projects/%s/statuses/" % project, {}),
        ("GET", "/api/v2/project/task-field-rules/", by_project),
        ("GET", "/api/v2/agent/features/", {}),
        ("GET", "/api/v2/project/saved-task-filters/", {**by_team, **by_project}),
        ("GET", "/api/v2/project/custom-fields/", by_project),
    ]
    again = [] if ONE_CHANNELS else [[channels]]
    return [leave, boot, shell, task_view, *again]


class RealBoot(HttpUser):
    weight = 1  # run.sh picks the classes by name (LOADTEST_CLASSES)
    _paced = constant_pacing(EVERY_S)

    def wait_time(self):
        if SYNC_S:
            return SYNC_S - (time.time() % SYNC_S)
        return type(self)._paced(self)

    def on_start(self):
        with open(SEED) as fh:
            self.seed = json.load(fh)
        self.user = random.choice(self.seed["users"])
        self.client.headers["Authorization"] = f"Bearer {self.user['access']}"
        if SYNC_S:
            time.sleep(SYNC_S - (time.time() % SYNC_S))

    def _fire(self, method, path, params):
        with self.client.request(
            method, path, params=params, name=f"boot {method} {path}", catch_response=True
        ) as resp:
            if resp.status_code in (200, 201, 204, 304):
                resp.success()
            else:
                resp.failure(f"HTTP {resp.status_code}: {resp.text[:120]}")

    @task
    def open_app(self):
        since = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        started = time.perf_counter()
        for stage in stages(
            self.seed["team_id"], self.user["user_id"], self.seed["project_id"], since
        ):
            group = Group()
            for entry in stage:
                group.spawn(self._fire, *entry)
            group.join()
        events.request.fire(
            request_type="JOURNEY",
            name=f"JOURNEY real boot ({'cold' if COLD else 'warm'})",
            response_time=(time.perf_counter() - started) * 1000,
            response_length=0,
            exception=None,
            context={},
        )
