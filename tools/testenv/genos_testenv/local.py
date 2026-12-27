"""The same plan in Docker on this machine: same images, variables, start commands, size limits and
time limit. Free. It shows that the variables are enough to start every service in production mode.

Like Railway, as far as it has caught us: Railway's own variables are there, and the web app has one
https address, behind a small proxy as Railway's edge is. Different: that address exists only on the
Docker network, and the web app is built by a small Dockerfile instead of Nixpacks.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from genos_rotate.errors import RotateError as Stop
from genos_rotate.secretstr import scrub

from .plan import DEADLINE, PLATFORM, REFERENCE, Service, plain

PROJECT = "genos-testenv-local"
PYTHON = "python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"
WEB_DOCKERFILE = """FROM node:24-trixie-slim@sha256:83079001d4ca6bf276035aa1c7b819b9542fc87a858a4fdc52ccc014bbf92143
WORKDIR /app
COPY . .
RUN npm ci --ignore-scripts --no-audit --no-fund && npx patch-package
"""
ADDRESS = "genos-test.up.railway.app"  # on the Docker network only
EDGE = "caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"


SHELL = ["sh", "-c", DEADLINE]


def host(service: str) -> str:
    return f"{service.lower()}.railway.internal"


def resolve(services: list[Service]) -> dict[str, dict[str, str]]:
    """References filled in, as Railway does it."""
    public = {s.name: s.public for s in services}
    raw = {s.name: {k: plain(v) for k, v in s.values.items()} for s in services}

    def fill(service: str, text: str) -> str:
        def one(match) -> str:
            owner, name = match[1] or service, match[2]
            if name == "RAILWAY_PRIVATE_DOMAIN":
                return host(owner)
            if name == "RAILWAY_PUBLIC_DOMAIN" and public[owner]:
                return ADDRESS
            if name not in raw[owner]:
                raise Stop(f"{service}: a reference to {owner}.{name}, which does not exist")
            return fill(owner, raw[owner][name])

        return REFERENCE.sub(one, text)

    return {s: {k: fill(s, v) for k, v in values.items()} for s, values in raw.items()}


def railways_own(service: Service) -> dict[str, str]:
    """What Railway adds to every container. An image may act on it: Postgres' does."""
    mine = {
        "RAILWAY_ENVIRONMENT": "test", "RAILWAY_ENVIRONMENT_NAME": "test", "RAILWAY_PROJECT_NAME": PROJECT,
        "RAILWAY_SERVICE_NAME": service.name, "RAILWAY_PRIVATE_DOMAIN": host(service.name),
    }  # fmt: skip
    return mine | ({"RAILWAY_PUBLIC_DOMAIN": ADDRESS} if service.public else {})


def docker(*args: str, stdin: bytes | None = None, quiet: bool = True, ok: tuple[int, ...] = (0,)) -> str:
    done = subprocess.run(["docker", *args], input=stdin, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE if quiet else None, check=False)  # fmt: skip
    if done.returncode not in ok:
        raise Stop(f"docker {args[0]} failed: {scrub((done.stderr or b'').decode(errors='replace'))[-1500:]}")
    return done.stdout.decode(errors="replace")


def _image(service: Service, commits: dict[str, str], repos: Path, env: dict[str, str]) -> str:
    spec = service.spec
    if "image" in spec:
        return spec["image"]
    commit, name = commits[spec["repo"]], service.name.lower()
    checkout = PLATFORM if spec["repo"] == "platform" else repos / f"genos-{spec['repo']}"
    context = subprocess.run(["git", "-C", str(checkout), "archive", commit], capture_output=True, check=False)
    if context.returncode:
        raise Stop(f"{checkout} has no commit {commit}: fetch it first")
    tag = f"{PROJECT}-{name}:{commit[:12]}"
    if service.name != "frontend":
        docker("build", "-q", "-t", tag, "-f", spec["dockerfile"], "-", stdin=context.stdout)
        return tag
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["tar", "-x", "-C", tmp], input=context.stdout, check=True)
        public = {k: v for k, v in env.items() if k.startswith("VITE_")}
        lines = "".join(f"ENV {k}={json.dumps(v)}\n" for k, v in public.items())
        (Path(tmp) / "testenv.Dockerfile").write_text(WEB_DOCKERFILE + lines + f"RUN {spec['build']}\n")
        docker("build", "-q", "-t", tag, "-f", f"{tmp}/testenv.Dockerfile", tmp)
    return tag


def up(services: list[Service], commits: dict[str, str], repos: Path, *, say) -> None:
    if docker("ps", "-aq", "--filter", f"label={PROJECT}"):
        raise Stop("a local test environment is there already: run `testenv local down` first")
    filled = resolve(services)
    values = {s.name: filled[s.name] | railways_own(s) for s in services}
    docker("network", "create", PROJECT)
    edge = f"exec caddy reverse-proxy --from https://{ADDRESS} --to {host('frontend')}:8080 --internal-certs"
    limits = {"TESTENV_RUN": edge, "STOP_AT": next(iter(values.values()))["STOP_AT"]}
    _run(Service("edge", {"memory_gb": 0.25, "cpu": 0.25}), EDGE, limits, SHELL, alias=ADDRESS)
    for wave in sorted({s.spec["wave"] for s in services}):
        mine = [s for s in services if s.spec["wave"] == wave]
        for service in mine:
            say(f"  building {service.name}")
            image = _image(service, commits, repos, values[service.name])
            if service.spec.get("before"):
                say(f"  {service.name}: migrations and search set-up")
                _run(service, image, values[service.name], ["sh", "-c", service.spec["before"]], before=True)
            _run(service, image, values[service.name], SHELL)
        for service in mine:
            _healthy(service)
            say(f"  started {service.name}")


def _run(service: Service, image: str, env: dict, command: list[str], *, before: bool = False, alias: str = "") -> None:
    """The values go in through a file only this user can read, removed at once. Never in the arguments."""
    name = alias or host(service.name)
    size = ["--memory", f"{service.spec['memory_gb']}g", "--cpus", str(service.spec["cpu"])]
    where = ["--rm"] if before else ["-d", "--name", f"{PROJECT}-{service.name}", "--network-alias", name]
    # `--env-file` cannot hold a value of several lines (a PEM key), so docker reads them from our own
    # environment: `--env NAME` without a value.
    names = [arg for key in env for arg in ("--env", key)]
    done = subprocess.run(
        ["docker", "run", *where, "--label", PROJECT, "--network", PROJECT, *size, *names,
         "--entrypoint", command[0], image, *command[1:]],
        env={**os.environ, **env}, capture_output=True, check=False,
    )  # fmt: skip
    if done.returncode:
        text = (done.stdout + done.stderr).decode(errors="replace")
        raise Stop(f"{service.name} did not start: {scrub(text)[-1500:]}")


def _healthy(service: Service, patience: int = 90) -> None:
    path, port = service.spec.get("health"), service.spec.get("port")
    container = f"{PROJECT}-{service.name}"
    for _ in range(patience):
        state = json.loads(docker("inspect", container))[0]["State"]
        if not state["Running"]:
            log = docker("logs", "--tail", "30", container)
            raise Stop(f"{service.name} stopped by itself (exit {state['ExitCode']}): {scrub(log)[-1500:]}")
        if not path:
            return
        code = f"import urllib.request as u; u.urlopen('http://{host(service.name)}:{port}{path}', timeout=4)"
        try:
            docker("run", "--rm", "--label", PROJECT, "--network", PROJECT, PYTHON, "python", "-c", code)
            return
        except Stop:
            time.sleep(2)
    raise Stop(f"{service.name} does not answer")


def check() -> int:
    """Runs the ordinary check inside the network. It trusts the certificate the small proxy made."""
    with tempfile.TemporaryDirectory() as tmp:
        docker("cp", f"{PROJECT}-edge:/data/caddy/pki/authorities/local/root.crt", f"{tmp}/root.crt")
        return subprocess.run(
            ["docker", "run", "--rm", "--label", PROJECT, "--network", PROJECT, "-v", f"{PLATFORM}/tools:/tools:ro",
             "-v", f"{tmp}/root.crt:/root.crt:ro", "-e", "SSL_CERT_FILE=/root.crt",
             PYTHON, "python", "-B", "/tools/testenv/testenv", "check", "--local"],
            check=False,
        ).returncode  # fmt: skip


def usage() -> str:
    """Memory and CPU in use now, for the numbers in cost.py."""
    names = docker("ps", "-q", "--filter", f"label={PROJECT}").split()
    return docker("stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}} {{.CPUPerc}}", *names) if names else ""


def down(*, say) -> None:
    ids = docker("ps", "-aq", "--filter", f"label={PROJECT}").split()
    if ids:
        docker("rm", "-f", "-v", *ids)
    docker("network", "rm", PROJECT, ok=(0, 1))
    say(f"  removed {len(ids)} containers")
