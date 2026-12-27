"""The real command against a fake Railway. No network, no login, no Docker; every value is made up."""

import contextlib
import http.client
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "rotate")]

from genos_rotate.errors import RotateError as Stop
from genos_testenv import check, cli, cost, guard, local, plan, railway

PRODUCTION_SECRET = "made-up-production-secret-0123456789"
WRITES = {"projectCreate", "projectDelete", "serviceCreate", "serviceInstanceUpdate", "deploymentStop",
          "serviceInstanceLimitsUpdate", "serviceDomainCreate", "variableCollectionUpsert",
          "serviceInstanceDeployV2"}  # fmt: skip


class Echo(BaseHTTPRequestHandler):
    """Says which server got the request, and what it was."""

    name = ""

    def do_GET(self):
        if self.headers.get("Upgrade"):
            self.send_response(101)
            self.send_header("Connection", "Upgrade")
            self.send_header("Upgrade", "websocket")
            self.end_headers()
            return
        text = f"{self.name} {self.path}"
        if self.command == "POST":
            text += " " + self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text.encode())

    do_POST = do_GET

    def log_message(self, *_):
        pass


def period(day: int) -> dict:
    start = datetime.now(UTC) - timedelta(days=day)
    return {"start": start.isoformat().replace("+00:00", "Z"),
            "end": (start + timedelta(days=31)).isoformat().replace("+00:00", "Z")}  # fmt: skip


class Fake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state.json"
        self.health: dict[str, list[int]] = {}  # path: the answers in order, the last one for ever
        self.asked: list[str] = []
        for name in ("railway", "gh"):
            os.symlink(HERE / "fake_railway.py", Path(tmp.name) / name)
        env = {"FAKE_STATE": str(self.path), "PATH": f"{tmp.name}:{os.environ['PATH']}"}
        for number in cli.SIGNALS:  # `up` changes them, and ignores them while it removes a failed start
            self.addCleanup(signal.signal, number, signal.getsignal(number))

        def answer(asker, _method, path, **_):
            self.asked.append(asker.address + path)
            left = self.health.get(path, [200])
            return check.Answer(left.pop(0) if len(left) > 1 else left[0], b"", {})

        network = mock.patch.object(check.Check, "call", answer)  # some tests call setUp again
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(time, "sleep"), network):
            patch.start()
            self.addCleanup(patch.stop)
        self.state = {
            "argv": [], "calls": [], "fail": {}, "started": [], "broken": "", "ended_later": "", "volumes": 0,
            "added_by_railway": {}, "changed_by_railway": {}, "used": 30.0, "limit": 50, "period": period(23),
            "projects": [{
                "id": "prod", "name": "genos", "description": None, "environments": ["production"], "shared": {},
                "services": {"backend-django": {"settings": {}, "vars": {
                    "DJANGO_SECRET_KEY": PRODUCTION_SECRET, "DJANGO_DEBUG": "false", "OPENSEARCH_PORT": "9200"}}},
            }],
        }  # fmt: skip

    def run_tool(self, *argv: str) -> tuple[int, str]:
        self.path.write_text(json.dumps(self.state))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(argv))
        self.state = json.loads(self.path.read_text())
        return code, out.getvalue()

    def called(self) -> set[str]:
        return {name for name, _ in self.state["calls"]}

    def names(self) -> list[str]:
        return [p["name"] for p in self.state["projects"]]

    def production(self, **variables: str):
        self.state["projects"][0]["services"]["backend-django"]["vars"] |= variables

    def assertNothingMade(self):
        self.assertEqual(self.called() & WRITES, set())


class Up(Fake):
    def test_dry_run_only_reads_and_never_asks_for_a_value(self):
        code, out = self.run_tool("up")
        self.assertEqual(code, 0, out)
        self.assertNothingMade()
        self.assertNotIn("variables", self.called())
        self.assertIn("Dry run", out)

    def test_apply_needs_yes(self):
        code, _ = self.run_tool("up", "--apply")
        self.assertEqual(code, 2)
        self.assertNothingMade()

    def test_start(self):
        code, out = self.run_tool("up", "--apply", "--yes", "--hours", "2")
        self.assertEqual(code, 0, out)
        services = next(p for p in self.state["projects"] if p["name"] == "genos-test")["services"]
        specs = plan.load()
        self.assertEqual(set(services), set(specs))
        for name, service in services.items():
            with self.subTest(name):
                self.assertEqual(service["settings"]["restartPolicyType"], "NEVER")
                self.assertEqual(service["settings"]["startCommand"], plan.START)
                own = {"TESTENV_RUN", "STOP_AT"} | ({"PORT"} if "port" in specs[name] else set())
                self.assertEqual(set(service["vars"]), set(specs[name]["env"]) | own)
                self.assertAlmostEqual(int(service["vars"]["STOP_AT"]), time.time() + 7200, delta=60)
                self.assertNotIn("<", service["vars"]["STOP_AT"])
        order = [name for name, _ in self.state["started"]]
        self.assertLess(order.index("Postgres"), order.index("backend-django"))
        self.assertLess(order.index("backend-django"), order.index("backend-flask"))
        commits = dict(self.state["started"])
        self.assertEqual(commits["backend-django"], "a" * 40)
        self.assertIsNone(commits["Postgres"])

        secrets = [services[s]["vars"][n] for s, spec in specs.items() for n, v in spec["env"].items() if "<make:" in v]
        self.assertGreater(len(secrets), 10)
        arguments = json.dumps(self.state["argv"])
        for value in [*secrets, PRODUCTION_SECRET]:
            self.assertNotIn(value, out)
            self.assertNotIn(json.dumps(value)[1:-1], arguments)

    def test_two_runs_share_no_secret(self):
        def secrets():
            made = plan.build(plan.load(), stop_at=1, api_dockerfile='CMD ["sh", "-c", "x"]')
            return {plan.plain(v) for s in made for v in s.values.values() if isinstance(v, plan.Secret)}

        self.assertEqual(secrets() & secrets(), set())

    def test_every_service_starts_with_every_address(self):
        code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual(code, 0, out)
        services = self.state["projects"][1]["services"]
        got = {name: service["got"] for name, service in services.items()}
        for name, spec in plan.load().items():
            for var in spec["env"]:
                with self.subTest(f"{name}: {var}"):
                    self.assertTrue(got[name][var])
                    self.assertNotIn("${{", got[name][var])
                    self.assertNotRegex(got[name][var], r"(//|@|^):")  # an address with no host
        front, api = got["frontend"], got["backend-django"]
        self.assertEqual(front["TO_API"], "backend-django.railway.internal:8080")
        self.assertEqual(front["TO_SOCKETS"], "backend-flask.railway.internal:8080")
        self.assertEqual(front["TO_COLLAB"], "backend-collab.railway.internal:8080")
        self.assertEqual(api["SOCKETS_INTERNAL_URL"], "http://backend-flask.railway.internal:8080")
        self.assertEqual(api["COLLAB_INTERNAL_URL"], "http://backend-collab.railway.internal:8080")
        for name, var in (("backend-flask", "DJANGO_BASEURL"), ("backend-collab", "DJANGO_BASE_URL")):
            self.assertEqual(got[name][var], "http://backend-django.railway.internal:8080/api/v2")
        address = "frontend-test-0a1b.up.railway.app"  # what the fake gave
        self.assertEqual(api["ALLOWED_HOSTS"], address)
        self.assertEqual(front["VITE_DJANGO_URL"], f"https://{address}")

    def test_a_production_address_on_its_private_network_is_no_shared_secret(self):
        self.production(SOCKETS_INTERNAL_URL="http://backend-flask.railway.internal:8080",
                        DJANGO_BASEURL="http://backend-django.railway.internal:8080/api/v2",
                        TO_API="backend-django.railway.internal:8080")  # fmt: skip
        code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual(code, 0, out)

    def test_refuses_a_start_with_an_empty_value(self):
        self.state["changed_by_railway"] = {"OPENSEARCH_HOST": ""}
        self.refused("backend-django", "OPENSEARCH_HOST")

    def test_up_waits_until_every_service_answers(self):
        self.health = {"/_health/api": [502, 404, 200]}
        code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual(code, 0, out)
        self.assertIn("ready until", out)
        asked = [a.removeprefix("https://frontend-test-0a1b.up.railway.app") for a in self.asked]
        self.assertEqual(asked.count("/_health/api"), 3)
        self.assertEqual(set(asked), set(check.HEALTH.values()))

    def test_a_service_that_never_answers_is_a_failed_start(self):
        self.health = {"/_health/api": [502]}
        with mock.patch.object(check, "START_ANSWER_S", 0):
            code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual((code, self.names()), (2, ["genos"]), out)
        self.assertIn("no answer within 0 s from: api (HTTP 502)", out)
        self.assertNotIn("ready until", out)

    def refused(self, *names: str):
        code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual(code, 2, out)
        for name in names:
            self.assertIn(name, out)
        self.assertEqual(self.names(), ["genos"])
        self.assertEqual(self.state["started"], [])
        return out

    def test_refuses_a_value_of_production_before_anything_is_made(self):
        value = plan.STAND_IN["OPENAI_API_KEY"]
        for where in ("own", "in a ring", "shared"):
            with self.subTest(where):
                self.setUp()
                if where == "shared":
                    self.state["projects"][0]["shared"] = {"X": value}
                else:
                    self.production(X=value if where == "own" else f"{PRODUCTION_SECRET},{value}")
                out = self.refused("backend-django: OPENAI_API_KEY")
                self.assertNothingMade()
                self.assertNotIn(value, out)

    def test_refuses_what_railway_would_hand_out_if_production_has_it(self):
        self.state["changed_by_railway"] = {"DJANGO_SECRET_KEY": PRODUCTION_SECRET}
        out = self.refused("backend-django: DJANGO_SECRET_KEY")
        self.assertIn("projectDelete", self.called())
        self.assertNotIn(PRODUCTION_SECRET, out)

    def test_refuses_when_production_cannot_be_read(self):
        self.state["fail"] = {"variables(projectId": "no access"}
        self.refused("no access")
        self.assertNothingMade()

    def test_refuses_a_variable_nobody_listed(self):
        self.state["added_by_railway"] = {"SURPRISE": "value-of-the-surprise"}
        self.assertNotIn("value-of-the-surprise", self.refused("SURPRISE"))

    def test_refuses_a_disk(self):
        self.state["volumes"] = 1
        self.refused("disk")

    def test_a_failed_start_is_removed(self):
        self.state["broken"] = "backend-django"
        code, _ = self.run_tool("up", "--apply", "--yes")
        self.assertEqual(code, 2)
        self.assertEqual(self.names(), ["genos"])
        self.assertNotIn("backend-flask", dict(self.state["started"]))

    def test_a_project_railway_does_not_list_yet_is_mentioned(self):
        self.state["fail"] = {"projectCreate": "timed out"}
        self.assertIn("testenv status", self.run_tool("up", "--apply", "--yes")[1])

    def test_a_failed_start_leaves_another_persons_alone(self):
        self.state["fail"] = {"projectCreate": "no"}
        self.state["appears"] = {"id": "theirs", "name": "genos-test", "description": f"{railway.MARK} theirs",
                                 "environments": ["test"], "services": {}}  # fmt: skip
        self.assertEqual(self.run_tool("up", "--apply", "--yes")[0], 2)
        self.assertEqual(self.names(), ["genos", "genos-test"])
        self.assertNotIn("projectDelete", self.called())

    def test_a_failed_start_can_be_kept(self):
        self.state["broken"] = "backend-django"
        self.run_tool("up", "--apply", "--yes", "--keep-failed")
        self.assertEqual(self.names(), ["genos", "genos-test"])

    def test_a_service_that_ends_after_its_start_is_a_failure(self):
        self.state["ended_later"] = "Redis"
        code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual((code, self.names()), (2, ["genos"]))
        self.assertIn("ended again: Redis", out)

    def test_only_the_web_app_has_an_address(self):
        self.run_tool("up", "--apply", "--yes")
        services = self.state["projects"][1]["services"]
        self.assertEqual([n for n, s in services.items() if s.get("domain")], ["frontend"])

    def test_a_closed_terminal_does_not_stop_the_removal(self):
        self.state["broken"] = "backend-django"
        self.path.write_text(json.dumps(self.state))
        with mock.patch("builtins.print", side_effect=OSError("the terminal is gone")), self.assertRaises(OSError):
            cli.main(["up", "--apply", "--yes"])  # the last line, for the person, has nowhere to go
        self.assertEqual([p["name"] for p in json.loads(self.path.read_text())["projects"]], ["genos"])

    def test_an_unexpected_answer_during_the_removal_is_said_loudly(self):
        with mock.patch.object(railway, "account", side_effect=KeyError("me")), io.StringIO() as out:
            with contextlib.redirect_stdout(out):
                cli._remove_after_failure("x")
            self.assertIn("COULD NOT REMOVE IT", out.getvalue())

    def test_a_failed_removal_is_said_loudly(self):
        self.state["broken"], self.state["fail"] = "backend-django", {"projectDelete": "not now"}
        _, out = self.run_tool("up", "--apply", "--yes")
        self.assertIn("COULD NOT REMOVE IT", out)

    def test_refuses_near_the_spending_limit(self):
        self.state["used"] = 36.0  # 23 of 31 days: about 48.5 at the end
        self.refused("spending limit")
        self.assertNothingMade()

    def test_refuses_a_second_one_and_a_long_one(self):
        self.assertEqual(self.run_tool("up", "--hours", "7")[0], 2)
        self.run_tool("up", "--apply", "--yes")
        code, out = self.run_tool("up")
        self.assertEqual(code, 2)
        self.assertIn("there already", out)


class Down(Fake):
    def test_down(self):
        self.run_tool("up", "--apply", "--yes")
        self.run_tool("down")
        self.assertEqual(self.names(), ["genos", "genos-test"])
        code, out = self.run_tool("down", "--apply", "--yes")
        self.assertEqual((code, self.names()), (0, ["genos"]), out)
        self.assertIn("is gone", out)
        self.assertEqual(self.run_tool("down", "--apply", "--yes")[0], 0)

    def test_never_deletes_what_it_did_not_make(self):
        for change in ({"description": "by hand"}, {"environments": ["test", "production"]}):
            with self.subTest(change):
                mine = {"id": "other", "name": "genos-test", "description": railway.MARK, "environments": ["test"]}
                self.state["projects"][1:] = [mine | {"services": {}} | change]
                code, _ = self.run_tool("down", "--apply", "--yes")
                self.assertEqual(code, 2)
                self.assertEqual(len(self.names()), 2)
                self.assertNothingMade()

    def test_status(self):
        self.assertIn("is off", self.run_tool("status")[1])
        self.run_tool("up", "--apply", "--yes")
        out = self.run_tool("status")[1]
        self.assertIn("ends 20", out)
        self.assertIn("backend-django  SUCCESS", out)


class TheList(unittest.TestCase):
    def test_nothing_real_can_be_added(self):
        for name in ("RESEND_API_KEY", "STRIPE_SECRET_KEY", "LIVEKIT_API_KEY", "CLAUDE_API_KEY", "GEMINI_SA_BASE64",
                     "APNS_PRIVATE_KEY", "WEBPUSH_VAPID_PRIVATE_KEY", "GITHUB_APP_PRIVATE_KEY"):  # fmt: skip
            with self.subTest(name), tempfile.NamedTemporaryFile("w", suffix=".json") as file:
                file.write(json.dumps({"api": {"env": {name: "x"}}}))
                file.flush()
                with self.assertRaises(Stop):
                    plan.load(Path(file.name))

    def test_openai_only_as_the_stand_in(self):
        good = plan.STAND_IN
        for env in ({"OPENAI_API_KEY": "sk-made-up"} | {"OPENAI_BASE_URL": good["OPENAI_BASE_URL"]},
                    {"OPENAI_API_KEY": good["OPENAI_API_KEY"]}, {"OPENAI_ORG": "x"},
                    good | {"OPENAI_BASE_URL": "https://api.openai.com/v1"}):  # fmt: skip
            with self.subTest(env), tempfile.NamedTemporaryFile("w", suffix=".json") as file:
                file.write(json.dumps({"api": {"env": env}, "embed": {"env": {}}}))
                file.flush()
                with self.assertRaises(Stop):
                    plan.load(Path(file.name))

    def test_no_real_email_and_no_ai(self):
        env = plan.load()["backend-django"]["env"]
        self.assertIn("dummy", env["EMAIL_BACKEND"])
        self.assertEqual(env["AI_AGENT_KILL_SWITCH"], "true")
        self.assertIn("${{embed.", env["OPENAI_BASE_URL"])

    def test_no_job_on_a_timer_and_no_disk(self):
        text = (plan.HERE / "services.json").read_text().lower()
        self.assertNotIn("cron", text)
        self.assertNotIn("volume", text)

    def test_commands_survive_their_single_quotes(self):
        self.assertNotIn("'", plan.DEADLINE)
        self.assertNotIn("'", plan.load()["backend-django"]["before"])

    def test_every_reference_is_filled_in(self):
        made = plan.build(plan.load(), stop_at=1, api_dockerfile='CMD ["sh", "-c", "x"]')
        everything = lambda: json.dumps([{k: plan.plain(v) for k, v in s.values.items()} for s in made])
        plan.fill(made)
        self.assertEqual(set(plan.REFERENCE.findall(everything())), {("frontend", "RAILWAY_PUBLIC_DOMAIN")})
        plan.fill(made, "one.example")
        self.assertNotIn("${{", everything())
        url = next(s for s in made if s.name == "backend-django").values["DATABASE_URL"]
        self.assertIsInstance(url, plan.Secret)  # it holds the database's password

    def test_words_and_switches_are_not_secrets(self):
        self.assertEqual(guard.pieces("true") | guard.pieces("9200") | guard.pieces("genos_app"), set())
        self.assertIn("p4ssw0rd-1", guard.pieces("postgresql://postgres:p4ssw0rd-1@host.example:5432/db"))
        self.assertIn("p4ssw0rd-1", guard.pieces("redis://default:p4ssw0rd-1@redis.railway.internal:6379"))
        self.assertEqual(guard.pieces("http://backend-django.railway.internal:8080/api/v2"), set())
        for value in ("http://a.railway.internal/hook/s3cr3t-token", "https://host.example:8080"):
            self.assertIn(value, guard.pieces(value))

    def test_nothing_to_compare_with_is_a_refusal(self):
        with self.assertRaises(Stop):
            guard.same_as_production({"api": {"X": "y"}}, set())

    def test_api_start_command(self):
        text = '# CMD in a comment\nCMD ["sh", "-c", "\\\n  a=\\"$B\\" && \\\n  exec gunicorn"]\n'
        self.assertEqual(plan.dockerfile_cmd(text), '  a="$B" &&   exec gunicorn')
        for other in ("FROM x\n", 'CMD ["python", "x.py"]\n', "CMD python x.py\n"):
            with self.assertRaises(Stop):
                plan.dockerfile_cmd(other)


class TimeLimit(unittest.TestCase):
    """The command every service starts with, run here for real."""

    def start(self, seconds: int, command: str) -> tuple[int, str, float]:
        began = time.monotonic()
        env = {**os.environ, "STOP_AT": str(int(time.time()) + seconds), "TESTENV_RUN": command}
        done = subprocess.run(plan.START, shell=True, env=env, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout, time.monotonic() - began

    def test_ends_at_its_time_without_looking_like_a_crash(self):
        code, _, took = self.start(2, "exec sleep 30")
        self.assertEqual(code, 0)
        self.assertLess(took, 10)

    def test_a_start_after_the_time_runs_nothing(self):
        code, out, _ = self.start(-5, "echo it ran")
        self.assertEqual(code, 0)
        self.assertNotIn("it ran", out)

    def test_a_real_crash_stays_a_crash(self):
        self.assertEqual(self.start(60, "exit 7")[0], 7)


class Cost(unittest.TestCase):
    def usage(self, used, day, limit=50.0):
        start = datetime(2026, 12, 4, tzinfo=UTC)
        self.now = start + timedelta(days=day)
        return cost.Usage(used, limit, start, start + timedelta(days=31))

    def test_forecast(self):
        self.assertAlmostEqual(self.usage(32.4, 23).by_period_end(self.now), 43.67, places=1)
        self.assertLess(self.usage(1.0, 0.1).by_period_end(self.now), 12)

    def test_no_limit_never_refuses(self):
        self.assertIn("no spending limit", cost.refuse_near_limit(self.usage(500, 20, None), 1, self.now))

    def test_at_most_counts_every_service(self):
        self.assertAlmostEqual(cost.at_most({"a": {"memory_gb": 1, "cpu": 1}}, 1), 60 * (0.000231 + 0.000463))
        self.assertLess(cost.expected(3), cost.at_most(plan.load(), 3))


class CheckCommand(unittest.TestCase):
    def test_nothing_there_is_a_fail(self):
        lines = []
        self.assertFalse(check.Check("http://127.0.0.1:9").run(lines.append))
        self.assertTrue(lines[-1].startswith("FAIL"))
        self.assertIn("Send a message: not tried", "\n".join(lines))

    def test_a_broken_answer_is_a_fail_and_not_a_crash(self):
        class Broken(Echo):
            def do_GET(self):
                self.send_response(500 if "health" in self.path else 200)
                self.send_header("Content-Length", "99")
                self.end_headers()
                self.wfile.write(b"short")

            do_POST = do_GET

        with ThreadingHTTPServer(("127.0.0.1", 0), Broken) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            lines = []
            self.assertFalse(check.Check(f"http://127.0.0.1:{server.server_port}").run(lines.append))
            server.shutdown()
        self.assertTrue(lines[-1].startswith("FAIL"))

    def test_the_whole_check_has_a_time_limit(self):
        with self.assertRaisesRegex(check.Failed, "whole check"):
            check.Check("http://127.0.0.1:9", limit=0).call("GET", "/")


class FrontWithoutAnAddress(unittest.TestCase):
    def test_it_does_not_start(self):
        good = {f"TO_{n}": f"{n.lower()}.railway.internal:8080" for n in ("API", "SOCKETS", "COLLAB")}
        command = ["node", "-e", (plan.HERE / "one-address.cjs").read_text()]
        for name, value in (("TO_API", ":8080"), ("TO_SOCKETS", ""), ("TO_COLLAB", "collab.railway.internal")):
            with self.subTest(name):
                env = {**os.environ, **good, name: value, "PORT": "0"}
                done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30, check=False)
                self.assertEqual(done.returncode, 1)
                self.assertEqual(done.stderr, f'web front: not started, {name} is not host:port: "{value}"\n')


class OneAddress(unittest.TestCase):
    """The small server in front of the web app, for real, with made-up servers behind it."""

    def setUp(self):
        self.ports = {}
        for name in ("API", "SOCKETS", "COLLAB"):
            server = ThreadingHTTPServer(("127.0.0.1", 0), type(name, (Echo,), {"name": name}))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            self.ports[f"TO_{name}"] = f"127.0.0.1:{server.server_port}"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        scripts = Path(folder.name) / "scripts"
        scripts.mkdir()
        (scripts / "serve-spa.mjs").write_text(
            'import http from "node:http";'
            'http.createServer((q, s) => s.end("APP " + q.url)).listen(process.env.PORT, "127.0.0.1");'
        )
        env = {**os.environ, **self.ports, "PORT": str(self.port)}
        command = ["node", "-e", (plan.HERE / "one-address.cjs").read_text()]
        self.server = subprocess.Popen(command, cwd=folder.name, env=env)
        self.addCleanup(self.server.wait)
        self.addCleanup(self.server.terminate)
        for _ in range(100):
            if self.get("/")[0] == 200:
                return
            time.sleep(0.1)
        self.fail("it did not start")

    def get(self, path, method="GET", body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body, {"Host": "one.example"})
            answer = connection.getresponse()
            return answer.status, answer.read().decode(), answer.headers
        except OSError:
            return 0, "", {}
        finally:
            connection.close()

    def live(self, path) -> str:
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as line:
            line.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n".encode())
            return line.makefile("rb").readline().decode()

    def test_each_path_reaches_its_server(self):
        for path, name in {
            "/api/v2/x?y=1": "API", "/media/a.png": "API", "/h/token": "API", "/oauth/token/": "API", "/.well-known/oauth-x": "API",
            "/socket.io/?EIO=4": "SOCKETS", "/oauth/success": "APP", "/workspace/api/": "APP", "/apis": "APP",
        }.items():  # fmt: skip
            with self.subTest(path):
                status, text, headers = self.get(path)
                self.assertEqual((status, text), (200, f"{name} {path}"))
                self.assertIn("noindex", headers["X-Robots-Tag"])
        self.assertEqual(self.get("/api/x", "POST", "hello")[1], "API /api/x hello")
        self.assertEqual(self.get("/robots.txt")[1], "User-agent: *\nDisallow: /\n")

    def test_the_other_servers_internal_routes_stay_inside(self):
        for path in ("/_collab", "/_collab/internal/replace-blocks", "/internal/emit"):
            self.assertTrue(self.get(path)[1].startswith("APP "), path)
        self.assertNotIn("101", self.live("/_collab/internal/replace-blocks"))
        self.assertNotIn("101", self.live("/api/v2/x"))

    def test_live_connections(self):
        self.assertIn("101", self.live("/_collab"))
        self.assertIn("101", self.live("/socket.io/?transport=websocket"))


if __name__ == "__main__":
    unittest.main()
