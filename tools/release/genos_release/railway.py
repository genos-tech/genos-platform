"""What runs on Railway: which branch each service follows, and which commit is live.

It uses tools/rotate's client (the operator's own `railway` login, retries on reads). No query here
asks for a variable, so there is no value that could be printed.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from genos_rotate.errors import RotateError
from genos_rotate.railway import _DONE
from genos_rotate.railway import Railway as Client

from .common import MAIN, OWNER, RELEASE, REPOS, ReleaseError, Repo, run

Q_STATE = """query($id: String!) { environment(id: $id) {
  deploymentTriggers(first: 200) { edges { node { serviceId repository branch } } }
  serviceInstances(first: 200) { edges { node { serviceId serviceName cronSchedule source { repo }
    activeDeployments { id status createdAt meta }
    latestDeployment { id status createdAt meta } } } } } }"""
Q_HISTORY = """query($input: DeploymentListInput!) { deployments(first: 60, input: $input) {
  edges { node { id status createdAt canRollback meta } } } }"""
M_ROLLBACK = """mutation($id: String!) { deploymentRollback(id: $id) }"""

FAILED = {"FAILED", "CRASHED", "SKIPPED", "NEEDS_APPROVAL"}
WAS_LIVE = _DONE | {"REMOVED"}  # a deployment that failed or crashed stays FAILED or CRASHED
BUSY = {"QUEUED", "WAITING", "INITIALIZING", "BUILDING", "DEPLOYING"}


@dataclass
class Deployment:
    id: str
    status: str
    created: str
    commit: str
    can_roll_back: bool = False


@dataclass
class Service:
    name: str
    id: str
    cron: bool
    repo: str
    branch: str | None
    live: Deployment | None
    newest: Deployment | None


@dataclass
class State:
    services: list[Service] = field(default_factory=list)

    def of(self, repo: Repo) -> list[Service]:
        """The web service first, then the scheduled jobs built from the same repository."""
        mine = [s for s in self.services if s.repo == repo.slug]
        return sorted(mine, key=lambda s: (s.name != repo.service, s.name))

    def web(self, repo: Repo) -> Service:
        for service in self.of(repo):
            if service.name == repo.service:
                return service
        raise ReleaseError(f"Railway has no service {repo.service} built from {repo.slug}")

    def live(self, repo: Repo) -> str:
        live = self.web(repo).live
        if not live or not live.commit:
            raise ReleaseError(f"{repo.service} has no healthy version live: look at Railway first")
        return live.commit

    def busy(self, repo: Repo) -> list[str]:
        return [s.name for s in self.of(repo) if s.newest and s.newest.status in BUSY]

    def mode(self) -> str:
        """`off` = every merge goes live (main), `on` = only releases do, `mixed` = half a switch."""
        branches = {s.branch for repo in REPOS for s in self.of(repo)}
        return {(MAIN,): "off", (RELEASE,): "on"}.get(tuple(branches), "mixed")


def _deployment(node: dict | None) -> Deployment | None:
    if not node:
        return None
    meta = node.get("meta") or {}
    return Deployment(node["id"], node["status"], node.get("createdAt") or "",
                      str(meta.get("commitHash") or ""), bool(node.get("canRollback")))  # fmt: skip


class Railway(Client):
    def __init__(self, project: str, environment: str, **kwargs):
        super().__init__(project, environment, **kwargs)
        self.start_timeout = 300  # how long a push may take to become a deployment

    def _api(self, document: str, variables: dict) -> dict:
        try:
            return super()._api(document, variables)
        except RotateError as error:
            raise ReleaseError(str(error)) from None

    def connect(self) -> None:
        try:
            super().connect()
        except RotateError as error:
            raise ReleaseError(str(error)) from None

    def state(self) -> State:
        env = self._api(Q_STATE, {"id": self.env_id})["environment"]
        branches = {}
        for edge in env["deploymentTriggers"]["edges"]:
            node = edge["node"]
            branches[node["serviceId"], node["repository"]] = node["branch"]
        state = State()
        for edge in env["serviceInstances"]["edges"]:
            node = edge["node"]
            repo = (node.get("source") or {}).get("repo") or ""
            if not repo.startswith(OWNER + "/"):
                continue
            active = [_deployment(d) for d in node.get("activeDeployments") or []]
            live = max((d for d in active if d.status in _DONE), key=lambda d: d.created, default=None)
            state.services.append(
                Service(node["serviceName"], node["serviceId"], bool(node["cronSchedule"]), repo,
                        branches.get((node["serviceId"], repo)), live,
                        _deployment(node.get("latestDeployment")))
            )  # fmt: skip
        return state

    def history(self, service: Service) -> list[Deployment]:
        edges = self._api(Q_HISTORY, {"input": {
            "projectId": self.project, "environmentId": self.env_id, "serviceId": service.id,
        }})["deployments"]["edges"]  # fmt: skip
        return [_deployment(e["node"]) for e in edges]

    def roll_back(self, deployment: Deployment) -> None:
        self._api(M_ROLLBACK, {"id": deployment.id})

    def wait(self, repo: Repo, commit: str, say, *, only: set[str] | None = None,
             not_these: frozenset[str] = frozenset()) -> None:  # fmt: skip
        """Until every service of `repo` (or `only`) has `commit` live, by a deployment that is not
        one of `not_these`. Raises at the first one that fails. Railway calls a deployment a success
        only after its health check passed."""
        started, waiting = time.monotonic(), None
        while True:
            services = [s for s in self.state().of(repo) if only is None or s.name in only]
            waiting = {s.name for s in services} if waiting is None else waiting
            seen = False
            for s in services:
                if s.name not in waiting:
                    continue
                new = s.newest if s.newest and s.newest.id not in not_these else None
                if s.live and s.live.commit == commit and s.live.id not in not_these:
                    waiting.discard(s.name)
                    if not s.cron:
                        say(f"  {s.name} is live ({time.monotonic() - started:.0f} s)")
                elif new and new.commit == commit and new.status in FAILED:
                    raise ReleaseError(f"{s.name}: the new version is {new.status} on Railway")
                elif new and new.commit != commit and new.status in BUSY:
                    raise ReleaseError(f"{s.name}: Railway is deploying {new.commit[:9]} instead")
                seen = seen or bool(new and new.commit == commit)
            if not waiting:
                jobs = sum(s.cron for s in services)
                if jobs:
                    say(f"  {jobs} scheduled job{'s' * (jobs > 1)} up to date")
                return
            waited = time.monotonic() - started
            if not seen and waited > self.start_timeout:
                raise ReleaseError(f"Railway started no deploy of {commit[:9]} for {', '.join(sorted(waiting))}")
            if waited > self.timeout:
                raise ReleaseError(f"not live after {self.timeout} s: {', '.join(sorted(waiting))}")
            time.sleep(self.poll)


def linked_project() -> str:
    """The project of the operator's `railway link`. Only its id is read."""
    try:
        return json.loads(run(["railway", "status", "--json"]).stdout)["id"]
    except (ValueError, KeyError):
        raise ReleaseError("no Railway project: run `railway link` here, or give --project") from None
