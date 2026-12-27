"""Railway, through the operator's own `railway` login (`railway api`, GraphQL).

Every write names the test project's id, which is found by its name AND its mark, and is never
production's (`own`).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime

from genos_rotate.errors import RotateError as Stop
from genos_rotate.proc import run
from genos_rotate.secretstr import Secret, scrub

from .cost import Usage
from .guard import hashes
from .plan import REPOS, START, Service, plain

PRODUCTION = "genos"
NAME = "genos-test"
MARK = "genos-testenv"  # starts the project's description; `down` deletes nothing without it
ENVIRONMENT = "test"
REGION = "asia-southeast1-eqsg3a"

Q_ME = """query { me { workspaces { id name
  customer { currentUsage billingPeriod { start end } usageLimit { hardLimit } }
  projects(first: 200) { edges { node { id name description deletedAt } } } } } }"""
Q_PROJECT = """query($id: String!) { project(id: $id) { id name description
  volumes(first: 50) { edges { node { id } } }
  deploymentTriggers(first: 50) { edges { node { id } } }
  environments(first: 50) { edges { node { id name
    serviceInstances(first: 200) { edges { node { serviceId serviceName restartPolicyType
      domains { serviceDomains { domain } } latestDeployment { id status deploymentStopped } } } } } } } } }"""
Q_VALUES = """query($p: String!, $e: String!, $s: String) {
  variables(projectId: $p, environmentId: $e, serviceId: $s) }"""
Q_DEPLOYMENT = "query($id: String!) { deployment(id: $id) { id status deploymentStopped } }"
M_PROJECT = "mutation($input: ProjectCreateInput!) { projectCreate(input: $input) { id } }"
M_SERVICE = "mutation($input: ServiceCreateInput!) { serviceCreate(input: $input) { id } }"
M_SETTINGS = """mutation($s: String!, $e: String!, $input: ServiceInstanceUpdateInput!) {
  serviceInstanceUpdate(serviceId: $s, environmentId: $e, input: $input) }"""
M_LIMITS = "mutation($input: ServiceInstanceLimitsUpdateInput!) { serviceInstanceLimitsUpdate(input: $input) }"
M_DOMAIN = "mutation($input: ServiceDomainCreateInput!) { serviceDomainCreate(input: $input) { domain } }"
M_VARIABLES = "mutation($input: VariableCollectionUpsertInput!) { variableCollectionUpsert(input: $input) }"
M_DEPLOY = """mutation($s: String!, $e: String!, $c: String) {
  serviceInstanceDeployV2(serviceId: $s, environmentId: $e, commitSha: $c) }"""
M_STOP = "mutation($id: String!) { deploymentStop(id: $id) }"
M_DELETE = "mutation($id: String!) { projectDelete(id: $id) }"
DOCUMENTS = [
    Q_ME, Q_PROJECT, Q_VALUES, Q_DEPLOYMENT, M_PROJECT, M_SERVICE, M_SETTINGS, M_LIMITS, M_DOMAIN,
    M_VARIABLES, M_DEPLOY, M_STOP, M_DELETE,
]  # fmt: skip

FAILED = {"FAILED", "CRASHED", "REMOVED", "SKIPPED", "NEEDS_APPROVAL"}


def runs(deployment: dict | None) -> bool:
    return bool(deployment) and deployment["status"] == "SUCCESS" and not deployment["deploymentStopped"]


def ask(document: str, variables: dict | None = None) -> dict:
    """Reads are tried again after a blip. A write is not: it may have worked."""
    tries = 4 if document.startswith("query") else 1
    for attempt in range(1, tries + 1):
        try:
            raw = run(
                ["railway", "api", document, "--variables", "@-", "--compact"],
                stdin=json.dumps(variables or {}),
            )
            answer = json.loads(raw)
            if answer.get("errors"):
                text = "; ".join(str(e.get("message", "")) for e in answer["errors"])
                raise Stop(f"Railway refused: {scrub(text)[:300]}")
            return answer.get("data", answer)
        except ValueError:
            problem = Stop("railway api returned something that is not JSON")
        except Stop as stop:
            problem = stop
        if attempt < tries:
            time.sleep(3 * attempt)
    raise problem


def nodes(connection: dict) -> list[dict]:
    return [edge["node"] for edge in connection["edges"]]


@dataclass
class Account:
    workspace: str
    production: str
    leftovers: list[dict]
    usage: Usage


def account() -> Account:
    """The workspace that holds production, its use this month, and any test project left in it."""
    for workspace in ask(Q_ME)["me"]["workspaces"]:
        projects = [p for p in nodes(workspace["projects"]) if not p["deletedAt"]]
        production = [p["id"] for p in projects if p["name"] == PRODUCTION]
        if len(production) != 1:
            continue
        customer = workspace["customer"]
        period = customer["billingPeriod"]
        limit = (customer["usageLimit"] or {}).get("hardLimit")
        start, end = (datetime.fromisoformat(period[k].replace("Z", "+00:00")) for k in ("start", "end"))
        return Account(
            workspace["id"],
            production[0],
            [p for p in projects if p["name"] == NAME],
            Usage(customer["currentUsage"], limit, start, end),
        )
    raise Stop(f"this Railway login sees no workspace with one project named '{PRODUCTION}'")


def _environments(project: str) -> dict[str, dict]:
    return {e["name"]: e for e in nodes(ask(Q_PROJECT, {"id": project})["project"]["environments"])}


def production_hashes(project: str) -> set[bytes]:
    """Every value production has, as keyed hashes. The values themselves are gone when this returns."""
    out: set[bytes] = set()
    for environment in _environments(project).values():
        ids = [i["serviceId"] for i in nodes(environment["serviceInstances"])]
        for service in [None, *ids]:
            values = ask(Q_VALUES, {"p": project, "e": environment["id"], "s": service})["variables"]
            out |= hashes(v for v in values.values() if isinstance(v, str))
    return out


@dataclass
class TestProject:
    id: str
    environment: str
    description: str
    instances: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def own(cls, account: Account, project: str) -> TestProject:
        """Reads the project again and refuses unless every sign says it is ours."""
        data = ask(Q_PROJECT, {"id": project})["project"]
        environments = nodes(data["environments"])
        if (
            project == account.production
            or data["name"] != NAME
            or not (data["description"] or "").startswith(MARK)
            or [e["name"] for e in environments] != [ENVIRONMENT]
        ):
            raise Stop(f"the project named '{NAME}' was not made by this tool. Nothing was changed; look at it by hand")
        instances = {i["serviceName"]: i for i in nodes(environments[0]["serviceInstances"])}
        found = cls(project, environments[0]["id"], data["description"], instances)
        found.volumes = len(nodes(data["volumes"]))
        found.triggers = len(nodes(data["deploymentTriggers"]))
        return found

    @classmethod
    def create(cls, account: Account, description: str) -> TestProject:
        made = ask(M_PROJECT, {"input": {
            "name": NAME, "description": f"{MARK} {description}", "workspaceId": account.workspace,
            "defaultEnvironmentName": ENVIRONMENT, "isPublic": False, "prDeploys": False,
        }})["projectCreate"]["id"]  # fmt: skip
        return cls.own(account, made)

    volumes = 0
    triggers = 0

    @property
    def domains(self) -> dict[str, str]:
        found = {n: i["domains"]["serviceDomains"] for n, i in self.instances.items()}
        return {n: d[0]["domain"] for n, d in found.items() if d}

    def add(self, service: Service) -> tuple[str, str]:
        """An empty service first, so that nothing is built or started before its variables are there.
        Returns its id, and its public address if it has one."""
        spec = service.spec
        made = ask(M_SERVICE, {"input": {
            "projectId": self.id, "environmentId": self.environment, "name": service.name,
        }})["serviceCreate"]["id"]  # fmt: skip
        settings = {
            "source": {"image": spec["image"]} if "image" in spec else {"repo": REPOS[spec["repo"]]},
            "startCommand": START,
            "restartPolicyType": "NEVER",
            "numReplicas": 1,
            "region": REGION,
        }
        optional = {
            "builder": spec.get("builder"),
            "buildCommand": spec.get("build"),
            "dockerfilePath": spec.get("dockerfile"),
            "healthcheckPath": spec.get("health"),
            "healthcheckTimeout": 300 if spec.get("health") else None,
            "preDeployCommand": [f"sh -c '{spec['before']}'"] if spec.get("before") else None,
            "preDeployTimeoutSeconds": 900 if spec.get("before") else None,
        }
        settings |= {k: v for k, v in optional.items() if v is not None}
        ask(M_SETTINGS, {"s": made, "e": self.environment, "input": settings})
        ask(M_LIMITS, {"input": {
            "serviceId": made, "environmentId": self.environment,
            "memoryGB": spec["memory_gb"], "vCPUs": spec["cpu"],
        }})  # fmt: skip
        if not service.public:
            return made, ""
        domain = ask(M_DOMAIN, {"input": {
            "serviceId": made, "environmentId": self.environment, "targetPort": spec["port"],
        }})["serviceDomainCreate"]["domain"]  # fmt: skip
        return made, domain

    def set_variables(self, service_id: str, values: dict[str, str | Secret]) -> None:
        """`replace`: the service then has these variables and no other."""
        ask(M_VARIABLES, {"input": {
            "projectId": self.id, "environmentId": self.environment, "serviceId": service_id,
            "variables": {k: plain(v) for k, v in values.items()}, "replace": True, "skipDeploys": True,
        }})  # fmt: skip

    def rendered(self, service_id: str) -> dict[str, str]:
        """What the service will really get, references filled in. Not printed by anyone."""
        values = ask(Q_VALUES, {"p": self.id, "e": self.environment, "s": service_id})["variables"]
        return {k: v for k, v in values.items() if isinstance(v, str) and not k.startswith("RAILWAY_")}

    def deploy(self, service_id: str, commit: str | None) -> str:
        return ask(M_DEPLOY, {"s": service_id, "e": self.environment, "c": commit})["serviceInstanceDeployV2"]


def wait(deployments: dict[str, str], *, timeout: int, say, poll: float = 5) -> None:
    waiting, deadline = dict(deployments), time.monotonic() + timeout
    while waiting:
        for name, deployment in list(waiting.items()):
            now = ask(Q_DEPLOYMENT, {"id": deployment})["deployment"]
            if now["status"] in FAILED or (now["status"] == "SUCCESS" and not runs(now)):
                raise Stop(f"{name}: the deployment is {now['status']} and not running. Log: railway logs {deployment}")
            if runs(now):
                say(f"  started {name}")
                del waiting[name]
        if waiting and time.monotonic() > deadline:
            raise Stop(f"not started in {timeout // 60} minutes: {', '.join(waiting)}")
        if waiting:
            time.sleep(poll)


def delete(account: Account, project: str, *, say, patience: int = 12, poll: float = 5) -> None:
    """Stops what runs, deletes the project, and looks that it is gone."""
    own = TestProject.own(account, project)
    for name, instance in own.instances.items():
        latest = instance["latestDeployment"]
        if latest and not latest["deploymentStopped"] and latest["status"] not in FAILED:
            try:
                ask(M_STOP, {"id": latest["id"]})
            except Stop as stop:  # the delete below is what counts
                say(f"  could not stop {name} first: {stop}")
    ask(M_DELETE, {"id": project})
    for _ in range(patience):
        left = next(iter(_projects_left(project)), None)
        if left is None:
            say("  the project is gone")
            return
        time.sleep(poll)
    raise Stop("Railway still lists the test project. Delete it in the dashboard: genos-test, Settings, Danger")


def _projects_left(project: str) -> list[dict]:
    return [
        p
        for workspace in ask(Q_ME)["me"]["workspaces"]
        for p in nodes(workspace["projects"])
        if p["id"] == project and not p["deletedAt"]
    ]
