"""The real command against a fake Railway. No network, no login, no Docker; every value is made up."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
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


def period(day: int) -> dict:
    start = datetime.now(UTC) - timedelta(days=day)
    return {"start": start.isoformat().replace("+00:00", "Z"),
            "end": (start + timedelta(days=31)).isoformat().replace("+00:00", "Z")}  # fmt: skip


class Fake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state.json"
        for name in ("railway", "gh"):
            os.symlink(HERE / "fake_railway.py", Path(tmp.name) / name)
        env = {"FAKE_STATE": str(self.path), "PATH": f"{tmp.name}:{os.environ['PATH']}"}
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)
        self.state = {
            "argv": [], "calls": [], "fail": {}, "started": [], "broken": "", "volumes": 0,
            "added_by_railway": {}, "used": 30.0, "limit": 50, "period": period(23),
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

    def refused(self, *names: str):
        code, out = self.run_tool("up", "--apply", "--yes")
        self.assertEqual(code, 2, out)
        for name in names:
            self.assertIn(name, out)
        self.assertEqual(self.names(), ["genos"])
        self.assertEqual(self.state["started"], [])
        return out

    def test_refuses_a_value_of_production_before_anything_is_made(self):
        value = plan.load()["backend-django"]["env"]["OPENAI_API_KEY"]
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

    def test_refuses_a_filled_in_reference_that_equals_production(self):
        self.production(X="https://backend-flask.up.railway.app")
        out = self.refused("backend-django: SOCKETS_INTERNAL_URL")
        self.assertIn("projectDelete", self.called())
        self.assertNotIn("backend-flask.up.railway.app", out)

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

    def test_a_failed_start_can_be_kept(self):
        self.state["broken"] = "backend-django"
        self.run_tool("up", "--apply", "--yes", "--keep-failed")
        self.assertEqual(self.names(), ["genos", "genos-test"])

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
        self.assertNotIn("${{", json.dumps(local.resolve(made)))

    def test_words_and_switches_are_not_secrets(self):
        self.assertEqual(guard.pieces("true") | guard.pieces("9200") | guard.pieces("genos_app"), set())
        self.assertIn("p4ssw0rd-1", guard.pieces("postgresql://postgres:p4ssw0rd-1@host.example:5432/db"))
        self.assertIn("p4ssw0rd-1", guard.pieces("redis://default:p4ssw0rd-1@redis.railway.internal:6379"))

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
    def test_refuses_production(self):
        for url in ("https://genosai.dev", "https://api.genosai.dev", "nonsense"):
            with self.assertRaises(check.Failed):
                check.refuse_production({"backend-django": url})
        check.refuse_production({"backend-django": "https://x.up.railway.app"})

    def test_nothing_there_is_a_fail(self):
        lines = []
        urls = dict.fromkeys(cli.PUBLIC, "http://127.0.0.1:9")
        self.assertFalse(check.Check(urls, "https://x").run(lines.append))
        self.assertTrue(lines[-1].startswith("FAIL"))
        self.assertIn("Send a message: not tried", "\n".join(lines))

    def test_the_whole_check_has_a_time_limit(self):
        with self.assertRaisesRegex(check.Failed, "whole check"):
            check.Check({"a": "http://127.0.0.1:9"}, "x", limit=0).call("a", "GET", "/")


if __name__ == "__main__":
    unittest.main()
