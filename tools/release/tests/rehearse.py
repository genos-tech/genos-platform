"""Rehearse the hotfix and the rollback for every service, on the made-up production, and time them.

    cd tools/release && python3 -B -m tests.rehearse

The times are the command's own (git, checks, waiting logic). Railway's build and deploy come on top:
see genos-docs operations/ROLLBACK.md. Nothing real is reached.
"""

import time

from genos_release.common import REPOS

from .harness import ReleaseTest, git


class Rehearsal(ReleaseTest):
    def runTest(self):
        rows = []

        def timed(path: str, repo, *argv):
            started = time.monotonic()
            self.assertEqual(self.do(*argv), 0, self.text)
            rows.append((path, repo.key, time.monotonic() - started))

        for repo in REPOS:
            person = self.people[repo.name]
            good = self.railway.commit(repo.service)
            person.merge(1, {"fault": "1"}, "Fault")
            self.railway.settle()
            timed("rollback, releases off (today)", repo, "rollback", repo.key)
            self.assertEqual(self.railway.commit(repo.service), good)
            person.merge(2, {"fault": "fixed"}, "Fix")  # the merge that ends the rollback
            self.railway.settle()
        self.turn_on()
        for number, repo in enumerate(REPOS, 10):
            person = self.people[repo.name]
            good = self.railway.commit(repo.service)
            person.merge(number, {"waits": "1"}, "Waits")
            fix = person.merge(number + 10, {"urgent": "1"}, "Urgent")
            timed("hotfix, one commit of main", repo, "hotfix", repo.key, "--commit", fix)
            live = self.railway.commit(repo.service)
            self.assertNotIn("waits", git(person.remote, "ls-tree", "--name-only", live).split())
            timed("rollback, releases on", repo, "rollback", repo.key)
            self.assertEqual(self.railway.commit(repo.service), good)
        print("\n| Path | " + " | ".join(r.key for r in REPOS) + " |\n| --- |" + " --- |" * len(REPOS))
        for path in dict.fromkeys(row[0] for row in rows):
            print(f"| {path} | " + " | ".join(f"{s:.1f} s" for p, _, s in rows if p == path) + " |")


if __name__ == "__main__":
    import unittest

    unittest.main(argv=["rehearse", "tests.rehearse.Rehearsal"], module=None)
