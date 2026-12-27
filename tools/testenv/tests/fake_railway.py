#!/usr/bin/env python3
"""A fake `railway` and `gh`: one workspace in a JSON file ($FAKE_STATE), with production in it.

Every value here is made up. It keeps what Railway keeps, so a test can look at what `up` really set
and, in "got", at what each service really started with. As seen on the real one: a reference to
another service that is not deployed yet is empty."""

import json
import os
import re
import sys

PATH = os.environ["FAKE_STATE"]
state = json.load(open(PATH))
state["argv"].append(sys.argv)


def end(answer=None, error=""):
    json.dump(state, open(PATH, "w"))
    if error:
        sys.stderr.write(error)
        sys.exit(1)
    print(json.dumps(answer) if not isinstance(answer, str) else answer)
    sys.exit(0)


if os.path.basename(sys.argv[0]) == "gh":
    if "/commits/" in sys.argv[2]:
        end("a" * 40)
    end('FROM x\nCMD ["sh", "-c", "\\\n  echo $PORT && \\\n  exec gunicorn"]\n')

document, variables = sys.argv[2], json.loads(sys.stdin.read())
data = variables.get("input", {})
edges = lambda rows: {"edges": [{"node": r} for r in rows]}


def public(name):
    return f"{name}-test-0a1b.up.railway.app"  # not to be guessed from the name, as the real one


def rendered(project, service, name):
    value = project["services"][service]["vars"][name]

    def one(match):
        owner = match[1] or service
        if owner != service and project["services"][owner].get("status") != "SUCCESS":
            return ""
        if match[2] == "RAILWAY_PRIVATE_DOMAIN":
            return f"{owner.lower()}.railway.internal"
        if match[2] == "RAILWAY_PUBLIC_DOMAIN":
            return public(owner)
        return rendered(project, owner, match[2])

    return re.sub(r"\$\{\{(?:([\w-]+)\.)?(\w+)\}\}", one, value)


def by_id(project_id):
    return next(p for p in state["projects"] if p["id"] == project_id)


for word, message in state["fail"].items():
    if word in document:
        if state.get("appears"):  # somebody else was faster
            state["projects"].append(state.pop("appears"))
        end(error=message)

state["calls"].append([re.findall(r"\w+", document.split("{", 1)[1])[0], variables])
if document.startswith("query { me"):
    rows = [{k: p[k] for k in ("id", "name", "description")} | {"deletedAt": None} for p in state["projects"]]
    end({"data": {"me": {"workspaces": [{"id": "w", "name": "w", "projects": edges(rows), "customer": {
        "currentUsage": state["used"], "billingPeriod": state["period"],
        "usageLimit": {"hardLimit": state["limit"]} if state["limit"] else None}}]}}})
if "project(id" in document:
    p = by_id(variables["id"])
    instances = [
        {"serviceId": n, "serviceName": n, "restartPolicyType": s["settings"].get("restartPolicyType", "ON_FAILURE"),
         "domains": {"serviceDomains": [{"domain": public(n)}] if s.get("domain") else []},
         "latestDeployment": {"id": n, "status": s["status"], "deploymentStopped": n == state["ended_later"]}
         if s.get("status") else None}
        for n, s in p["services"].items()]
    end({"data": {"project": {"id": p["id"], "name": p["name"], "description": p["description"],
         "volumes": edges([{"id": "v"}] * state["volumes"]), "deploymentTriggers": edges([]),
         "environments": edges([{"id": p["id"] + "-e", "name": n, "serviceInstances": edges(instances)}
                                for n in p["environments"]])}}})
if "variables(projectId" in document:
    p, service = by_id(variables["p"]), variables["s"]
    if service is None:
        end({"data": {"variables": p.get("shared", {})}})
    values = {n: rendered(p, service, n) for n in p["services"][service]["vars"]}
    if p["name"] == "genos-test":
        values |= state["added_by_railway"]
        values |= {k: v for k, v in state["changed_by_railway"].items() if k in values}
    end({"data": {"variables": values | {"RAILWAY_PROJECT_ID": p["id"]}}})
if "deployment(id" in document:
    name = variables["id"]
    end({"data": {"deployment": {"id": name, "status": "FAILED" if name == state["broken"] else "SUCCESS",
                                 "deploymentStopped": False}}})
if "projectCreate" in document:
    state["projects"].append({"id": "new", "name": data["name"], "description": data["description"],
                              "environments": [data["defaultEnvironmentName"]], "services": {}})
    end({"data": {"projectCreate": {"id": "new"}}})
if "projectDelete" in document:
    state["projects"] = [p for p in state["projects"] if p["id"] != variables["id"]]
    end({"data": {"projectDelete": True}})
test = next((p for p in state["projects"] if p["id"] == "new"), None)
if "serviceCreate" in document:
    test["services"][data["name"]] = {"vars": {}, "settings": {}}
    assert "source" not in data and "variables" not in data, "a source here would start a build at once"
    end({"data": {"serviceCreate": {"id": data["name"]}}})
if "serviceInstanceUpdate" in document:
    test["services"][variables["s"]]["settings"] = data
elif "serviceInstanceLimitsUpdate" in document:
    test["services"][data["serviceId"]]["limits"] = [data["memoryGB"], data["vCPUs"]]
elif "serviceDomainCreate" in document:
    test["services"][data["serviceId"]]["domain"] = True
    end({"data": {"serviceDomainCreate": {"domain": public(data["serviceId"])}}})
elif "variableCollectionUpsert" in document:
    assert data["skipDeploys"] is True and data["replace"] is True
    test["services"][data["serviceId"]]["vars"] = data["variables"]
elif "serviceInstanceDeployV2" in document:
    service = test["services"][variables["s"]]
    service["got"] = {n: rendered(test, variables["s"], n) for n in service["vars"]}
    service["status"] = "SUCCESS"
    state["started"].append([variables["s"], variables["c"]])
    end({"data": {"serviceInstanceDeployV2": variables["s"]}})
elif "deploymentStop" not in document:
    end(error="unknown document")
end({"data": {"ok": True}})
