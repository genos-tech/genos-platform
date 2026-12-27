import json
import re
import subprocess
import unittest
from pathlib import Path

from genos_release import common, github, railway, switch
from genos_release.engine import OFF

from .harness import HERE, ReleaseTest, git

PLATFORM = HERE.parents[2]


class OffTests(ReleaseTest):
    """Today: every merge goes live by itself."""

    def test_mode_is_read_from_the_services(self):
        self.assertEqual(self.run_it("mode"), 0)
        self.assertIn("OFF: every merge to main goes live by itself.", self.text)
        self.assertIn("genos-api: main <- backend-django + 2 scheduled job(s)", self.text)
        self.railway.services["frontend"]["branch"] = "release"
        self.run_it("mode")
        self.assertIn("MIXED", self.text)
        self.assertEqual(self.do("go"), 1)
        self.assertIn("finish the switch first", self.text)

    def test_go_and_hotfix_refuse_with_one_sentence(self):
        sha = self.web.merge(1, {"a": "1"})
        before = self.remotes()
        for command in (["go"], ["hotfix", "web", "--commit", sha]):
            self.assertEqual(self.do(*command), 1)
            self.assertEqual(self.text.strip(), OFF)
        self.assertEqual(self.remotes(), before)

    def test_plan_is_the_default_and_shows_what_is_merged_and_not_live(self):
        self.railway.ignore_pushes = True
        self.api.merge(11, {"origin/migrations/0358_a.py": "x"}, "Add a table (MIP-1)", "MIP-1-table")
        self.api.merge(12, {"b.py": "x"}, "Squashed", squash=True)
        self.api.write({"c.py": "x"}, "By hand")
        git(self.api.path, "push", "-q", "origin", "main")
        before = self.remotes()
        self.assertEqual(self.run_it(), 0)
        self.assertIn("2 merged and not live", self.text)
        self.assertIn("#11 Add a table (MIP-1)", self.text)
        self.assertIn("#12 Squashed", self.text)
        self.assertRegex(self.text, r"without a pull request: \w{9} By hand")
        self.assertIn("Database migrations: 0358_a", self.text)
        self.assertEqual(self.text.count("Nothing waits."), 3)
        self.assertEqual(self.remotes(), before)

    def test_plan_says_what_railway_is_deploying(self):
        self.web.merge(1, {"a": "1"})
        self.railway._advance()
        self.run_it("plan")
        self.assertIn("Railway is deploying now: frontend", self.text)

    def test_a_pull_request_inside_another_is_counted_and_main_merged_into_a_branch_is_not(self):
        self.railway.ignore_pushes = True
        p = self.web.path
        git(p, "checkout", "-q", "-b", "base")
        git(p, "checkout", "-q", "-b", "stacked")
        self.web.write({"s": "1"}, "stacked work")
        git(p, "checkout", "-q", "base")
        git(p, "merge", "-q", "--no-ff", "stacked", "-m", "Merge pull request #21 from genos-tech/stacked", "-m", "Inner")
        git(p, "checkout", "-q", "main")
        self.web.merge(23, {"z": "1"}, "Other", "other")
        git(p, "checkout", "-q", "base")
        git(p, "merge", "-q", "--no-ff", "main", "-m", "Merge main into base")
        git(p, "checkout", "-q", "main")
        git(p, "merge", "-q", "--no-ff", "base", "-m", "Merge pull request #22 from genos-tech/base", "-m", "Outer")
        git(p, "push", "-q", "origin", "main")
        self.run_it("plan")
        for line in ("#21 Inner", "#22 Outer", "#23 Other", "3 merged and not live"):
            self.assertIn(line, self.text)
        self.assertNotIn("without a pull request", self.text)

    def test_both_flags_are_needed(self):
        before = self.remotes()
        for flag in ("--apply", "--yes"):
            self.assertEqual(self.run_it("switch", "on", flag), 1)
            self.assertIn("needs both --apply and --yes", self.text)
        self.assertEqual(self.remotes(), before)


class SwitchTests(ReleaseTest):
    def test_a_dry_run_prints_every_step_and_changes_nothing(self):
        before = self.remotes()
        self.assertEqual(self.run_it("switch", "on", "--check-plan"), 0)
        self.assertEqual(self.text.count('+    source: github("genos-tech/'), 7)
        self.assertIn('branch: "release"', self.text)
        self.assertIn("4 branch change(s) and nothing else", self.text)
        self.assertIn("3 branch change(s) and nothing else", self.text)
        self.assertIn("+ branch rule", self.text)
        self.assertIn("Dry run: nothing changed", self.text)
        self.assertEqual(self.remotes(), before)
        self.assertEqual((self.iac.applied, self.github.opened, self.github.rules), ([], [], []))
        self.assertEqual(self.railway.state().mode(), "off")

    def test_on_starts_at_what_is_live_then_a_merge_waits(self):
        live = self.web.tip()
        self.assertEqual(self.do("switch", "on"), 0, self.text)
        self.assertEqual(self.web.tip("release"), live)
        self.assertEqual(self.railway.state().mode(), "on")
        self.assertEqual(len(self.github.rules), 4)
        self.assertEqual(sorted(p["repo"] for p in self.github.opened), ["genos-api", "genos-platform"])
        self.assertEqual(self.railway.services["opensearch"]["branch"], "main")
        self.web.merge(1, {"a": "1"})
        self.railway.settle()
        self.assertEqual(self.railway.commit("frontend"), live)

    def test_off_is_one_command_too_and_says_what_goes_live(self):
        self.turn_on()
        new = self.web.merge(7, {"a": "1"}, "Waits")
        self.assertEqual(self.run_it("switch", "off"), 0)
        self.assertIn("#7 Waits", self.text)
        self.assertEqual(self.railway.state().mode(), "on")
        self.assertEqual(self.do("switch", "off"), 0, self.text)
        self.assertEqual(self.railway.state().mode(), "off")
        self.railway.settle()
        self.assertEqual(self.railway.commit("frontend"), new)
        self.run_it("go")
        self.assertEqual(self.text.strip(), OFF)

    def test_on_again_after_off_moves_the_old_release_branch_forward(self):
        self.turn_on()
        self.assertEqual(self.do("switch", "off"), 0, self.text)
        self.railway.settle()
        new = self.web.merge(8, {"b": "1"})
        self.railway.settle()
        self.assertEqual(self.do("switch", "on"), 0, self.text)
        self.assertEqual(self.web.tip("release"), new)

    def test_a_plan_with_anything_else_applies_nothing(self):
        self.iac.extra = [{"severity": "safe", "summary": "Delete variable backend-django.SECRET", "details": ["s3cr3t"]}]
        before = self.remotes()
        self.assertEqual(self.do("switch", "on"), 1)
        self.assertIn("Delete variable backend-django.SECRET", self.text)
        self.assertNotIn("s3cr3t", self.text)
        self.assertEqual((self.iac.applied, self.remotes()), ([], before))

    def test_off_refuses_while_main_lacks_a_live_hotfix(self):
        self.turn_on()
        sha = self.web.merge(9, {"a": "1"})
        self.assertEqual(self.do("hotfix", "web", "--commit", sha), 0, self.text)
        self.assertEqual(self.do("switch", "off"), 1)
        self.assertIn("this would undo it", self.text)

    def test_switching_twice_does_nothing(self):
        self.assertEqual(self.do("switch", "off"), 0)
        self.assertIn("off already", self.text)

    def test_a_switch_that_stopped_before_its_pull_requests_is_finished_by_a_second_run(self):
        self.github.no_pulls = True
        self.assertEqual(self.do("switch", "on"), 1)
        self.assertEqual(self.railway.state().mode(), "on")
        self.github.no_pulls = False
        self.assertEqual(self.run_it("switch", "on"), 0)
        self.assertEqual(self.text.count("on main does not say release yet"), 2)
        self.assertEqual(self.do("switch", "on"), 0, self.text)
        self.assertEqual(sorted(p["repo"] for p in self.github.opened), ["genos-api", "genos-platform"])
        for pull in self.github.opened:
            self.people[pull["repo"]].merge_remote(900, pull["head"])
        self.run_it("switch", "on")
        self.assertEqual(self.text.strip(), "Releases are on already.")

    def test_on_refuses_right_after_a_rollback(self):
        self.web.merge(1, {"a": "bad"})
        self.railway.settle()
        self.assertEqual(self.do("rollback", "web"), 0, self.text)
        self.assertEqual(self.do("switch", "on"), 1)
        self.assertIn("was rolled back from", self.text)
        self.web.merge(2, {"a": "good"})
        self.railway.settle()
        self.assertEqual(self.do("switch", "on"), 0, self.text)

    def test_the_real_railway_files_are_understood(self):
        text = (PLATFORM / switch.FILE).read_text()
        new = switch.edited(text, "release")
        self.assertEqual(new.count('branch: "release"'), 4)
        # Not compared with `text`: after the switch the real file says release.
        self.assertEqual(switch.edited(new, "main"), switch.edited(text, "main"))
        self.assertNotIn("genos-tech/genos-api", (PLATFORM / ".railway/data.ts").read_text())
        with self.assertRaises(common.ReleaseError):
            switch.edited('github("genos-tech/genos-api")', "release")

    def test_problems(self):
        def plan(**change):
            base = {"severity": "safe", "summary": "Update web source.branch", "details": ['source.branch (null → "release")']}
            return {"ok": True, "changeSet": {"changes": [base | change]}}

        self.assertEqual(switch.problems(plan(), "release"), [])
        self.assertEqual(switch.problems(plan(details=['source.branch ("release" → null)']), "main"), [])
        for bad in (plan(severity="destructive"), plan(summary="Update web start"), plan(details=['source.branch (null → "x")']),
                    plan(details=[]), plan(details=['source.branch (null → "release")', "env.X"]), {}, {"ok": False}):  # fmt: skip
            self.assertTrue(switch.problems(bad, "release"), bad)


class GoTests(ReleaseTest):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def test_order_api_first_web_last_jobs_with_the_api(self):
        tips = {"web": self.web.merge(1, {"a": "1"}), "collab": self.collab.merge(2, {"a": "1"}),
                "sockets": self.sockets.merge(3, {"a": "1"}), "api": self.api.merge(4, {"a": "1"})}  # fmt: skip
        self.assertEqual(self.do("go"), 0, self.text)
        order = re.findall(r"(?m)^\S.* \((genos-\w+)\) \w{9} -> ", self.text)
        self.assertEqual(order, ["genos-api", "genos-sockets", "genos-collab", "genos-frontend"])
        for service, key in {"backend-django": "api", "schedule-tick": "api", "email-notify": "api", "backend-flask": "sockets",
                             "backend-collab": "collab", "collab-orphan-sweep": "collab", "frontend": "web"}.items():  # fmt: skip
            self.assertEqual(self.railway.commit(service), tips[key], service)
        self.assertEqual(self.do("go"), 0)
        self.assertIn("Nothing waits: no release.", self.text)

    def test_a_dry_run_changes_nothing(self):
        self.web.merge(1, {"a": "1"})
        before = self.remotes()
        self.assertEqual(self.run_it("go"), 0)
        self.assertIn("Dry run", self.text)
        self.assertEqual(self.remotes(), before)

    def test_stops_at_the_first_failure_and_refuses_the_next_day(self):
        for n, p in enumerate((self.api, self.sockets, self.web), 1):
            p.merge(n, {"a": "1"})
        web, old = self.railway.commit("frontend"), self.railway.commit("backend-flask")
        self.railway.fail["backend-flask"] = "FAILED"
        self.assertEqual(self.do("go"), 1)
        self.assertIn("STOPPED at genos-sockets: backend-flask: the new version is FAILED", self.text)
        self.assertIn("Live: genos-api. Not started: genos-frontend.", self.text)
        self.assertIn("Released", self.text)  # the api is live: its notes are not lost
        self.assertEqual((self.railway.commit("frontend"), self.railway.commit("backend-flask")), (web, old))
        self.run_it("plan")
        self.assertIn("the last release failed or was rolled back", self.text)
        self.assertEqual(self.do("go", "--after-rollback"), 1)
        self.assertIn("Merge the fix first", self.text)
        fixed = self.sockets.merge(5, {"a": "2"})
        self.assertEqual(self.do("go"), 1)
        self.assertIn("--after-rollback", self.text)
        self.assertEqual(self.do("go", "--after-rollback"), 0, self.text)
        self.assertEqual(self.railway.commit("backend-flask"), fixed)

    def test_a_failed_scheduled_job_stops_it_too(self):
        self.api.merge(1, {"a": "1"})
        self.web.merge(2, {"a": "1"})
        self.railway.fail["schedule-tick"] = "CRASHED"
        self.assertEqual(self.do("go"), 1)
        self.assertIn("schedule-tick: the new version is CRASHED", self.text)
        self.assertIn("Live: genos-api.", self.text)  # people have it: the notes are not lost
        self.assertIn("- A change ([genos-api #1]", self.text)
        self.assertEqual(self.do("go"), 0, self.text)  # the web app can go; the job is still named
        self.assertIn("genos-api is live, but not in: schedule-tick", self.text)

    def test_stops_when_railway_starts_nothing(self):
        self.web.merge(1, {"a": "1"})
        self.railway.ignore_pushes = True
        self.assertEqual(self.do("go"), 1)
        self.assertIn("Railway started no deploy", self.text)

    def test_stops_when_the_page_does_not_answer(self):
        self.api.merge(1, {"a": "1"})
        self.web.merge(2, {"a": "1"})
        self.down.add(common.BY_KEY["api"].health)
        self.assertEqual(self.do("go"), 1)
        self.assertIn("does not answer 200", self.text)
        self.assertIn("Not started: genos-frontend", self.text)

    def test_red_or_unfinished_checks_stop_it_before_anything_moves(self):
        self.api.merge(1, {"a": "1"})
        sha = self.web.merge(2, {"a": "1"})
        before = self.remotes()
        for result, words in (("failure", "is not green: tests"), ("pending", "checks did not finish: tests")):
            self.github.checks[sha] = result
            self.assertEqual(self.do("go"), 1)
            self.assertIn(words, self.text)
            self.assertEqual(self.remotes(), before)
        self.assertEqual(self.do("go", "--skip-checks"), 0, self.text)

    def test_a_check_that_is_not_there_yet_is_not_green(self):
        sha = self.web.merge(2, {"a": "1"})
        self.github.missing.add(sha)
        self.assertEqual(self.do("go"), 1)
        self.assertIn("checks did not finish: tests", self.text)

    def test_a_newer_merge_that_cancels_the_checks_is_taken_instead(self):
        old = self.web.merge(2, {"a": "1"}, "Old")
        self.github.checks[old] = "cancelled"
        look, new = self.github.wait_green, []

        def merge_first(*args):
            if not new:
                new.append(self.web.merge(3, {"b": "1"}, "New"))
            return look(*args)

        self.github.wait_green = merge_first
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertEqual(self.railway.commit("frontend"), new[0])
        self.assertIn("- New (", self.text)

    def test_cancelled_checks_of_a_chosen_commit_stop_it(self):
        old = self.web.merge(2, {"a": "1"})
        self.web.merge(3, {"b": "1"})
        self.github.checks[old] = "cancelled"
        self.assertEqual(self.do("go", "--to", f"web={old}"), 1)
        self.assertIn("gh run rerun", self.text)

    def test_looks_again_right_before_it_moves(self):
        """Someone rolls the web app back by hand while the api is released."""
        self.web.merge(1, {"a": "bad"})
        self.assertEqual(self.do("go"), 0, self.text)
        good = self.railway.services["frontend"]["list"][1]
        self.api.merge(2, {"a": "1"})
        self.web.merge(3, {"b": "1"})
        look = self.github.wait_green

        def roll_back_meanwhile(*args):
            look(*args)
            self.railway._api(railway.M_ROLLBACK, {"id": good["id"]})
            self.railway.settle()

        self.github.wait_green = roll_back_meanwhile
        self.assertEqual(self.do("go"), 1)
        self.assertIn("STOPPED at genos-frontend: another version went live meanwhile", self.text)
        self.assertEqual(self.railway.commit("frontend"), good["meta"]["commitHash"])

    def test_nothing_goes_out_on_top_of_a_service_that_is_down(self):
        self.web.merge(1, {"a": "1"})
        self.down.add(common.BY_KEY["api"].health)
        before = self.remotes()
        self.assertEqual(self.do("go"), 1)
        self.assertIn("Server: https://api.genosai.dev/api/v2/health/ does not answer 200", self.text)
        self.assertEqual(self.remotes(), before)

    def test_one_repository_alone_and_up_to_a_commit(self):
        api = self.railway.commit("backend-django")
        self.api.merge(1, {"a": "1"})
        first = self.web.merge(2, {"a": "1"}, "First")
        self.web.merge(3, {"b": "1"}, "Second")
        self.assertEqual(self.do("go", "web", "--to", f"web={first}"), 0, self.text)
        self.assertIn("NOT in this release, but waiting: genos-api", self.text)
        self.assertEqual((self.railway.commit("frontend"), self.railway.commit("backend-django")), (first, api))
        self.assertNotIn("Second", self.text)

    def test_only_commits_of_main(self):
        git(self.web.path, "checkout", "-q", "-b", "side")
        sha = self.web.write({"x": "1"}, "side")
        git(self.web.path, "push", "-q", "origin", "side")
        git(self.web.path, "checkout", "-q", "main")
        self.assertEqual(self.do("go", "--to", f"web={sha}"), 1)
        self.assertIn("is not on main", self.text)
        for bad in ("web=--force", "web=$(id)", "shop=abcdef1", "web"):
            self.assertEqual(self.do("go", "--to", bad), 1, bad)

    def test_waits_while_railway_deploys(self):
        self.web.merge(1, {"a": "1"})
        self.railway._start(self.railway.services["frontend"], "frontend", self.web.tip("release"))
        self.assertEqual(self.do("go"), 1)
        self.assertIn("Railway is deploying now (frontend)", self.text)

    def test_two_runs_at_once(self):
        with self.make("").only_me():
            self.assertEqual(self.do("go"), 1)
        self.assertIn("another release command is running", self.text)


class NotesTests(ReleaseTest):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def comments(self):
        self.run_it("comments")
        return {c["task"]: c for c in map(json.loads, self.text.splitlines())}

    def test_notes_and_one_comment_per_task(self):
        self.api.merge(1, {"a": "1", "origin/migrations/0400_x.py": "x"}, "Server half", "report-api")
        self.web.merge(2, {"a": "1"}, "Web half (MIP-50)", "MIP-50-report")
        self.github.texts["genos-api", 1] = ("report-api", "Server half", "Part of [MIP-50](https://x/task/9)\nLike MIP-77.\n")
        self.github.texts["genos-frontend", 2] = ("MIP-50-report", "Web half (MIP-50)", "")
        self.github.texts["genos-api", 3] = None
        self.api.merge(4, {"b": "1"}, "Other", "other")
        self.github.texts["genos-api", 4] = ("other", "Other", "part of MIP-60")
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertIn("- Server half ([genos-api #1](https://github.com/genos-tech/genos-api/pull/1))", self.text)
        self.assertIn("Database: 1 migration(s), up to 0400_x", self.text)
        found = self.comments()
        self.assertEqual(sorted(found), ["MIP-50", "MIP-60"])
        self.assertIn("genos-api #1", found["MIP-50"]["text"])
        self.assertIn("genos-frontend #2", found["MIP-50"]["text"])
        self.assertNotIn("one part", found["MIP-50"]["text"])
        self.assertIn("one part of the task", found["MIP-60"]["text"])
        self.assertEqual(self.run_it("comments", "--posted", found["MIP-50"]["release"]), 0)
        self.assertEqual(self.comments(), {})
        self.assertEqual(self.run_it("comments", "--posted", "../../x"), 1)

    def test_a_title_is_data(self):
        evil = "Done\x1b[2J `rm -rf /` [click](https://evil.example) @Ken <b> $(id)"
        self.web.merge(3, {"a": "1"}, evil, "x-MIP-9")
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertNotIn("\x1b", self.text)
        self.assertNotIn("](https://evil", self.text)
        self.assertNotIn("@Ken", self.text)
        self.assertNotIn("evil", self.comments()["MIP-9"]["text"])
        for call in self.github.calls:
            self.assertNotIn("evil", " ".join(call))

    def test_github_trouble_does_not_fail_a_release_that_is_live(self):
        self.web.merge(3, {"a": "1"}, "Fine (MIP-9)")
        self.github.broken = True
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertIn("tasks named only in their text are missed", self.text)
        self.assertEqual(sorted(self.comments()), ["MIP-9"])

    def test_an_issue_number_in_a_title_does_not_lose_the_others(self):
        self.web.merge(5, {"b": "1"}, "Fix sign-in", squash=True)  # "(#5)" is an issue
        self.web.merge(6, {"a": "1"}, "Fine", "fine")
        self.github.issues.add(("genos-frontend", 5))
        self.github.texts["genos-frontend", 6] = ("fine", "Fine", "Part of MIP-7")
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertEqual(sorted(self.comments()), ["MIP-7"])

    def test_a_merge_written_with_a_colon(self):
        p = self.web.path
        git(p, "checkout", "-q", "-b", "side")
        self.web.write({"s": "1"}, "work")
        git(p, "checkout", "-q", "main")
        git(p, "merge", "-q", "--no-ff", "side", "-m", "Merge pull request #8 from genos-tech:fix/clock-MIP-3210", "-m", "Clock")
        git(p, "push", "-q", "origin", "main")
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertEqual(sorted(self.comments()), ["MIP-3210"])

    def test_a_rollback_takes_the_comments_back(self):
        self.web.merge(1, {"a": "1"}, "Bad (MIP-4)")
        self.api.merge(2, {"a": "1"}, "Good (MIP-5)")
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertEqual(self.do("rollback", "web"), 0, self.text)
        found = self.comments()
        self.assertEqual(sorted(found), ["MIP-5"])
        self.run_it("comments", "--posted", found["MIP-5"]["release"])
        self.assertEqual(self.do("rollback", "api"), 0, self.text)
        self.assertIn('told "live" and are not now: MIP-5', self.text)


class HotfixTests(ReleaseTest):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def test_one_commit_of_main_without_the_rest_then_back_to_main(self):
        self.web.merge(1, {"big": "1"}, "Big (MIP-1)", "big")
        fix = self.web.merge(2, {"small": "1"}, "Fix (MIP-2)", "fix")
        api = self.railway.commit("backend-django")
        before = self.remotes()
        self.assertEqual(self.run_it("hotfix", "web", "--commit", fix), 0)
        self.assertEqual(self.remotes(), before)
        self.assertEqual(self.do("hotfix", "web", "--commit", fix), 0, self.text)
        live = self.railway.commit("frontend")
        self.assertEqual(git(self.web.remote, "ls-tree", "--name-only", live).split(), ["README.md", "small"])
        self.assertEqual(self.railway.commit("backend-django"), api)
        self.run_it("comments")
        self.assertEqual([json.loads(line)["task"] for line in self.text.splitlines()], ["MIP-2"])
        # The next release refuses until main holds the same commit, then lists only the rest.
        self.assertEqual(self.do("go"), 1)
        self.assertIn("holds a hotfix that is not in", self.text)
        self.web.merge_remote(900, self.github.opened[0]["head"])
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertIn("#1 Big", self.text)
        self.assertNotIn("#2 ", self.text)
        self.assertNotIn("#900 ", self.text)

    def test_a_branch_made_from_release(self):
        self.web.merge(1, {"big": "1"})
        p = self.web.path
        git(p, "fetch", "-q", "origin")
        git(p, "checkout", "-q", "-b", "urgent", "origin/release")
        sha = self.web.write({"small": "1"}, "Urgent")
        git(p, "push", "-q", "origin", "urgent")
        git(p, "checkout", "-q", "main")
        self.assertEqual(self.do("hotfix", "web", "--branch", "urgent"), 0, self.text)
        self.assertEqual(self.railway.commit("frontend"), sha)
        self.assertIn("merge https://github.com/genos-tech/genos-frontend/pull/900 with a merge commit", self.text)

    def test_what_it_refuses(self):
        self.web.merge(1, {"file": "one\n"})
        needs = self.web.merge(2, {"file": "one\ntwo\n"})
        self.web.merge(3, {"file": "one\ntwo\nthree\n"}, branch="late")
        git(self.web.path, "push", "-q", "origin", "late")
        before = self.remotes()
        for args, words in (
            (["--commit", self.web.tip()], "does not fit on what is live"),
            (["--commit", needs], "does not fit on what is live"),
            (["--commit", self.web.tip("release")], "is live already"),
            (["--branch", "nothing"], "push it first"),
            (["--branch", "--upload-pack=x"], None),
            (["--branch", "../x"], "is not a branch name"),
        ):
            if words is None:
                with self.assertRaises(SystemExit):
                    self.do("hotfix", "web", *args)
                continue
            self.assertEqual(self.do("hotfix", "web", *args), 1, args)
            self.assertIn(words, self.text)
        self.assertEqual(self.remotes(), before)

    def test_a_conflict_with_main_is_said_at_once(self):
        fix = self.web.merge(2, {"small": "1"})
        self.github.conflict = True
        release = self.web.tip("release")
        self.assertEqual(self.do("hotfix", "web", "--commit", fix), 1)
        self.assertIn("conflicts with main, so GitHub starts no checks", self.text)
        self.assertEqual(self.web.tip("release"), release)
        self.assertEqual(self.do("hotfix", "web", "--commit", fix, "--skip-checks"), 0, self.text)

    def test_red_checks_stop_it(self):
        fix = self.web.merge(2, {"small": "1"})
        release, look = self.web.tip("release"), self.github.wait_green
        self.github.wait_green = lambda *a: (_ for _ in ()).throw(common.ReleaseError("not green"))
        self.assertEqual(self.do("hotfix", "web", "--commit", fix), 1)
        self.assertEqual(self.web.tip("release"), release)
        self.github.wait_green = look  # green now: the second try uses the same branch
        self.assertEqual(self.do("hotfix", "web", "--commit", fix), 0, self.text)
        self.assertEqual(self.railway.commit("frontend"), self.web.tip(f"hotfix-{fix[:9]}"))


class RollbackTests(ReleaseTest):
    def test_today_and_then_the_next_merge_brings_it_back(self):
        old = self.railway.commit("backend-django")
        self.api.merge(1, {"origin/migrations/0401_y.py": "x"}, "Bad")
        self.railway.settle()
        self.assertEqual(self.run_it("rollback", "api"), 0)
        self.assertEqual(self.railway.rolled, [])
        self.assertEqual(self.do("rollback", "api"), 0, self.text)
        self.assertIn("leaves production: #1 Bad", self.text)
        self.assertIn("The database does NOT go back: 0401_y", self.text)
        self.assertIn("the next merge to genos-api puts it back live", self.text)
        self.assertEqual((self.railway.commit("backend-django"), self.railway.rolled), (old, ["backend-django"]))

    def test_a_second_rollback_goes_further_back_not_forward(self):
        first = self.railway.commit("frontend")
        second = self.web.merge(1, {"a": "1"})
        self.railway.settle()
        self.web.merge(2, {"a": "2"})
        self.railway.settle()
        self.assertEqual(self.do("rollback", "web"), 0, self.text)
        self.assertEqual(self.railway.commit("frontend"), second)
        self.assertEqual(self.do("rollback", "web"), 0, self.text)
        self.assertEqual(self.railway.commit("frontend"), first)

    def test_with_the_scheduled_jobs(self):
        old = self.railway.commit("schedule-tick")
        self.api.merge(1, {"a": "1"})
        self.railway.settle()
        self.assertEqual(self.do("rollback", "api", "--jobs"), 0, self.text)
        self.assertEqual([self.railway.commit(s) for s in ("backend-django", "schedule-tick", "email-notify")], [old] * 3)

    def test_switched_on_the_daily_release_does_not_bring_it_back(self):
        self.turn_on()
        self.web.merge(1, {"a": "bad"})
        self.assertEqual(self.do("go"), 0, self.text)
        self.assertEqual(self.do("rollback", "web"), 0, self.text)
        self.web.merge(2, {"b": "1"})
        self.assertEqual(self.do("go"), 1)
        self.assertIn("--after-rollback", self.text)

    def test_a_crashed_service_can_go_back_and_a_failed_version_is_never_chosen(self):
        good = self.railway.commit("backend-django")
        self.railway.fail["backend-django"] = "FAILED"
        self.api.merge(1, {"a": "1"})
        self.railway.settle()
        self.api.merge(2, {"a": "2"})
        self.railway.settle()
        self.railway.services["backend-django"]["list"][0]["status"] = "CRASHED"
        self.assertEqual(self.run_it("plan"), 0)
        self.assertIn("backend-django has no healthy version live", self.text)
        self.assertIn("Web app (genos-frontend): live", self.text)
        self.assertEqual(self.do("rollback", "api"), 0, self.text)
        self.assertIn("backend-django is DOWN: its newest version is CRASHED", self.text)
        self.assertEqual(self.railway.commit("backend-django"), good)

    def test_no_stored_version(self):
        self.web.merge(1, {"a": "1"})
        self.railway.settle()
        for d in self.railway.services["frontend"]["list"]:
            d["canRollback"] = False
        self.assertEqual(self.do("rollback", "web"), 1)
        self.assertIn("Revert the pull request", self.text)


class SafetyTests(unittest.TestCase):
    def test_no_query_asks_for_a_variable(self):
        for name in ("Q_STATE", "Q_HISTORY", "M_ROLLBACK"):
            self.assertNotIn("variable", getattr(railway, name).lower())

    def test_no_forced_push_and_no_shell(self):
        for path in (Path(common.__file__).parent).glob("*.py"):
            text = path.read_text()
            self.assertNotIn("shell=True", text)
            self.assertNotRegex(text, r'"--force(-with-lease)?"(?!, str\(path\))')

    def test_task_ids_only_where_they_count(self):
        gh = github.GitHub()
        body = "Part of MIP-1\nSee MIP-2\n> closes mip-3\n"
        gh.api = lambda *a, **k: {"data": {"repository": {"p5": {"headRefName": "x", "title": "T", "body": body}}}}
        self.assertEqual(gh.tasks("genos-tech/x", [github.Pull(5, "T")]), {5: {"MIP-1": True, "MIP-3": False}})

    def test_the_command_starts(self):
        done = subprocess.run([str(HERE.parent / "release"), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("hotfix", done.stdout)


if __name__ == "__main__":
    unittest.main()
