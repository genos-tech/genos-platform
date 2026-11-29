"""Railway, through the operator's own `railway` login (`railway api`, GraphQL).

Why GraphQL and not `railway variable`: it returns values *unrendered*, so a
`${{other.VAR}}` reference is seen as a reference and is never overwritten by a
pasted copy; it sets several variables in one write; and all values travel on
stdin. Nothing here ever deploys as a side effect (`skipDeploys`): the deploy
is its own, visible step.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from .errors import RotateError
from .proc import run
from .secretstr import Plain, Secret, scrub

SHARED = "(shared variables)"

Q_PROJECT = """query($id: String!) { project(id: $id) { id name
  environments(first: 100) { edges { node { id name } } } } }"""
Q_ENV = """query($id: String!) { environment(id: $id) { id name
  serviceInstances(first: 200) { edges { node { serviceId serviceName cronSchedule } } } } }"""
Q_NAMES = """query($id: String!, $after: String) { environment(id: $id) {
  variables(first: 500, after: $after) {
    pageInfo { hasNextPage endCursor }
    edges { node { name isSealed serviceId references } } } } }"""
Q_VALUES = """query($p: String!, $e: String!, $s: String, $u: Boolean) {
  variables(projectId: $p, environmentId: $e, serviceId: $s, unrendered: $u) }"""
Q_DEPLOYMENTS = """query($input: DeploymentListInput!) {
  deployments(first: 1, input: $input) { edges { node { id status } } } }"""
M_UPSERT = """mutation($input: VariableCollectionUpsertInput!) {
  variableCollectionUpsert(input: $input) }"""
M_DELETE = """mutation($input: VariableDeleteInput!) { variableDelete(input: $input) }"""
M_REDEPLOY = """mutation($e: String!, $s: String!) {
  serviceInstanceRedeploy(environmentId: $e, serviceId: $s) }"""
M_BUILD = """mutation($e: String!, $s: String!) {
  serviceInstanceDeployV2(environmentId: $e, serviceId: $s) }"""
ALL_DOCUMENTS = [
    Q_PROJECT, Q_ENV, Q_NAMES, Q_VALUES, Q_DEPLOYMENTS, M_UPSERT, M_DELETE, M_REDEPLOY, M_BUILD,
]  # fmt: skip

_FAILED = {"FAILED", "CRASHED", "REMOVED", "SKIPPED", "NEEDS_APPROVAL"}
_DONE = {"SUCCESS", "SLEEPING"}


@dataclass(frozen=True)
class Held:
    """One variable on one service, as Railway lists it: never the value."""

    service: str
    name: str
    sealed: bool
    reference: bool


def is_reference(value: str) -> bool:
    return "${{" in value


class Railway:
    def __init__(self, project: str, environment: str, *, poll: float = 5, timeout: int = 900):
        self.project, self.environment = project, environment
        self.poll, self.timeout = poll, timeout
        self.env_id = ""
        self.service_ids: dict[str, str | None] = {}
        self.crons: set[str] = set()
        self.patient = False  # a rollback retries its writes too (they are idempotent)

    # ---- reads
    def _api(self, document: str, variables: dict) -> dict:
        """Reads are retried: one blip must not roll back a healthy round."""
        attempts = 4 if document.startswith("query") or self.patient else 1
        for left in range(attempts - 1, -1, -1):
            try:
                return self._once(document, variables)
            except RotateError:
                if not left:
                    raise
                time.sleep(self.poll * (attempts - left))
        raise AssertionError

    def _once(self, document: str, variables: dict) -> dict:
        raw = run(
            ["railway", "api", document, "--variables", "@-", "--compact"],
            stdin=json.dumps(variables),
        )
        try:
            answer = json.loads(raw)
        except ValueError:
            raise RotateError("railway api returned something that is not JSON") from None
        if answer.get("errors"):
            messages = "; ".join(str(e.get("message", "")) for e in answer["errors"])
            raise RotateError(f"Railway refused: {scrub(messages)[:300]}")
        return answer.get("data", answer)

    def connect(self) -> None:
        project = self._api(Q_PROJECT, {"id": self.project})["project"]
        envs = {e["node"]["name"]: e["node"]["id"] for e in project["environments"]["edges"]}
        if self.environment not in envs:
            raise RotateError(
                f"no environment '{self.environment}' in project {project['name']} "
                f"(has: {', '.join(sorted(envs))})"
            )
        self.env_id = envs[self.environment]
        nodes = self._api(Q_ENV, {"id": self.env_id})["environment"]["serviceInstances"]["edges"]
        self.service_ids = {n["node"]["serviceName"]: n["node"]["serviceId"] for n in nodes}
        self.service_ids[SHARED] = None
        self.crons = {n["node"]["serviceName"] for n in nodes if n["node"]["cronSchedule"]}

    def held(self) -> list[Held]:
        """Every variable name in the environment. Reads no value."""
        by_id = {v: k for k, v in self.service_ids.items()}
        out, after = [], None
        while True:
            page = self._api(Q_NAMES, {"id": self.env_id, "after": after})["environment"][
                "variables"
            ]
            for edge in page["edges"]:
                node = edge["node"]
                service = by_id.get(node["serviceId"])
                if service:
                    out.append(
                        Held(service, node["name"], bool(node["isSealed"]), bool(node["references"]))
                    )
            if not page["pageInfo"]["hasNextPage"]:
                return out
            after = page["pageInfo"]["endCursor"]

    def values(
        self, service: str, names: set[str], *, unrendered: bool, plain: bool = False
    ) -> dict[str, Secret]:
        """Only `names`. Wrapping every variable would make ordinary words ("production") secret."""
        data = self._api(
            Q_VALUES,
            {
                "p": self.project,
                "e": self.env_id,
                "s": self.service_ids[service],
                "u": unrendered,
            },
        )["variables"]
        kind = Plain if plain else Secret
        # A sealed variable comes back without a value.
        return {
            k: Plain(v) if is_reference(v) else kind(v)
            for k, v in data.items()
            if k in names and isinstance(v, str)
        }

    # ---- writes
    def set(self, service: str, values: dict[str, Secret]) -> None:
        self._api(
            M_UPSERT,
            {
                "input": {
                    "projectId": self.project,
                    "environmentId": self.env_id,
                    "serviceId": self.service_ids[service],
                    "variables": {k: v.reveal() for k, v in values.items()},
                    "replace": False,
                    "skipDeploys": True,
                }
            },
        )

    def unset(self, service: str, name: str) -> None:
        """Railway's delete has no `skipDeploys`, so it may start a deploy by itself. Harmless: the
        engine deletes only after all the round's other writes, and waits for the newest deploy."""
        self._api(
            M_DELETE,
            {
                "input": {
                    "projectId": self.project,
                    "environmentId": self.env_id,
                    "serviceId": self.service_ids[service],
                    "name": name,
                }
            },
        )

    def latest(self, service: str) -> tuple[str, str]:
        edges = self._api(
            Q_DEPLOYMENTS,
            {
                "input": {
                    "projectId": self.project,
                    "environmentId": self.env_id,
                    "serviceId": self.service_ids[service],
                }
            },
        )["deployments"]["edges"]
        return (edges[0]["node"]["id"], edges[0]["node"]["status"]) if edges else ("", "")

    def deploy(self, services: list[str], *, build: set[str], say) -> None:
        """Redeploy together, then wait until every one runs a NEW deployment."""
        before = {s: self.latest(s)[0] for s in services}
        for service in services:
            document = M_BUILD if service in build else M_REDEPLOY
            self._api(document, {"e": self.env_id, "s": self.service_ids[service]})
        waiting, deadline = set(services), time.monotonic() + self.timeout
        while waiting:
            for service in sorted(waiting):
                try:
                    deployment, status = self.latest(service)
                except RotateError:
                    continue  # ask again until the deadline
                if deployment == before[service]:
                    continue
                if status in _FAILED:
                    raise RotateError(f"{service}: the new deployment is {status}")
                if status in _DONE:
                    say(f"    deployed {service}")
                    waiting.discard(service)
            if waiting and time.monotonic() > deadline:
                raise RotateError(f"not deployed in time: {', '.join(sorted(waiting))}")
            if waiting:
                time.sleep(self.poll)

    def container(self, service: str, command: str, *, timeout: int = 600) -> str:
        """Run a command in the running container. It must never carry a secret.

        Not only the exit code is read: it is not certain that `railway ssh` passes it on.
        """
        out = run(
            [
                "railway", "ssh", "--project", self.project, "--environment", self.environment,
                "--service", service, command,
            ],
            timeout=timeout,
            with_stderr=True,
        )  # fmt: skip
        for line in out.splitlines():
            if re.search(r"CommandError|Unknown command|Traceback|cannot (rotate|hash):", line):
                raise RotateError(f"'{command}' failed: {scrub(line)[:200]}")
        return out
