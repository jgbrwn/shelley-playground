"""Exercise sync_base.sh's choice of upstream base against a stand-in gh.

The stand-in answers Test-run queries from TEST_STATE so every branch of the
gate is proven: follow the newest release, wait for its Test, and refuse a
base whose Test failed or never reported.
"""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parent
GH = r'''#!/usr/bin/env python3
import os, sys
assert sys.argv[1] == "api", sys.argv
state = os.environ["TEST_STATE"]  # status/conclusion, or empty for no run
# sync_base.sh asks gh for "status/conclusion" of the latest Test run.
print(state)
'''


class SyncBaseTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp()
        stub = Path(self.temp) / "gh"
        stub.write_text(GH)
        stub.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.temp}:{os.environ['PATH']}",
            # The scratch repositories are not the checkout, so the workflow's
            # git config does not reach them.
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
        }
        root = Path(self.temp) / "repo"
        root.mkdir()

    def run_git(self, *args):
        # Report git's own message when it fails; check=True alone hides it.
        result = subprocess.run(["git", *args], cwd=Path(self.temp) / "repo",
                                text=True, capture_output=True, env=self.env)
        if result.returncode:
            raise AssertionError(f"git {' '.join(args)}: {result.stderr.strip()}")

    def add(self, message: str, tag: str | None = None) -> str:
        self.run_git("commit", "-q", "--allow-empty", "-m", message)
        if tag:
            self.run_git("tag", tag)
        return self.run_git_output("rev-parse", "HEAD")

    def run_git_output(self, *args) -> str:
        return subprocess.run(["git", *args], cwd=Path(self.temp) / "repo", check=True,
                              text=True, capture_output=True).stdout.strip()

    def choose(self, state: str, poll: int = 0):
        # sync_base.sh reads upstream/main and tags, as the sync fetches them.
        if "upstream" not in self.run_git_output("remote"):
            self.run_git("remote", "add", "upstream", ".")
        self.run_git("fetch", "-q", "--tags", "upstream")
        return subprocess.run(
            [str(SCRIPTS / "sync_base.sh"), str(poll)], cwd=Path(self.temp) / "repo",
            text=True, capture_output=True, env={**self.env, "TEST_STATE": state},
        )

    def repo(self):
        self.run_git("init", "-q", "-b", "main")
        return Path(self.temp) / "repo"

    def test_follows_the_newest_release_not_main(self):
        self.repo()
        self.add("one", "v0.1.1")
        released = self.add("two", "v0.2.0")
        self.add("in flight after the release")
        result = self.choose("completed/success")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"base={released}\ntag=v0.2.0\n")

    def test_words_a_missing_run_differently(self):
        self.repo()
        self.add("one", "v0.1.0")
        result = self.choose("/", poll=0)
        self.assertEqual(result.returncode, 1)
        self.assertIn("No Test run yet", result.stderr)

    def test_waits_for_an_unproven_release_then_gives_up(self):
        self.repo()
        self.add("one", "v0.1.0")
        for state in ("in_progress/", "/"):
            with self.subTest(state):
                result = self.choose(state, poll=0)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Gave up after 0s", result.stderr)

    def test_refuses_a_release_whose_test_failed(self):
        self.repo()
        self.add("one", "v0.1.0")
        result = self.choose("completed/failure")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Upstream's Test failed on v0.1.0", result.stderr)

    def test_refuses_when_there_is_no_release(self):
        self.repo()
        self.add("unreleased")
        result = self.choose("completed/success")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No release tag", result.stderr)


if __name__ == "__main__":
    unittest.main()
