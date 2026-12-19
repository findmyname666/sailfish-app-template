import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


path = Path(__file__).resolve().parents[1] / ".github/actions/plan-candidates/plan.py"
workflow = runpy.run_path(str(path))
git = workflow["git"]
plan = workflow["plan"]
api_globals = plan.__globals__


class CandidatePlanTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        current = Path.cwd()
        self.addCleanup(os.chdir, current)
        os.chdir(directory.name)
        env = patch.dict(os.environ, {
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
            "GIT_CONFIG_KEY_1": "tag.gpgsign", "GIT_CONFIG_VALUE_1": "false",
        })
        env.start()
        self.addCleanup(env.stop)
        git("init", "--quiet", "-b", "main")
        Path("app.spec").write_text("Version:    1.2.3\nRelease:    1\n")
        Path("app.pro").write_text("REL = 1\n")
        self.commit("Before automation")
        Path("legacy-marker").touch()
        self.older = self.commit("Older merge")
        self.newer = self.commit("Newer merge")
        self.config = {
            "spec": "app.spec", "qmake_project": "app.pro", "paths": ["src/", "LICENSE"],
            "history_markers": ["legacy-marker"], "spec_release_spaces": 4,
        }
        self.event = {
            "GITHUB_REPOSITORY": "example/app", "GITHUB_REF_NAME": "main",
            "DEFAULT_BRANCH": "main", "GITHUB_SHA": self.newer, "PREVIEW": "true",
        }
        self.pulls = []
        self.all_pulls = {}
        self.releases = []
        self.files = {}
        self.addCleanup(patch.stopall)
        patch.dict(api_globals, api=self.api).start()

    def commit(self, message):
        git("add", ".")
        git("commit", "--quiet", "--allow-empty", "-m", message)
        return git("rev-parse", "HEAD")

    def add_pull(self, number, revision, files, branch="main"):
        pull = {"number": number, "merge_commit_sha": revision, "merged_at": "today",
                "base": {"ref": branch}}
        self.pulls.append(pull)
        self.all_pulls[number] = pull
        self.files[number] = files

    def api(self, repo, path, *, payload=None, paginate=False):
        self.assertEqual(repo, "example/app")
        if payload is not None:
            self.fail(f"Preview tried to mutate {path}")
        if not paginate:
            return self.all_pulls[int(path.split("/")[1])]
        if path.startswith("releases?"):
            return self.releases
        if path.startswith("pulls?"):
            return self.pulls
        if path.endswith("/files?per_page=100"):
            return self.files[int(path.split("/")[1])]
        self.fail(f"Unexpected API path {path}")

    def reserve_newer(self, tag="v1.2.3-0.rc.3"):
        git("switch", "--quiet", "--detach", self.newer)
        release = tag.split("-", 1)[1]
        Path("app.spec").write_text(f"Version:    1.2.3\nRelease:    {release}\n")
        Path("app.pro").write_text(f"REL = {release}\n")
        packaged = self.commit(f"Package PR #11 as {tag}")
        git("tag", tag, packaged)
        git("switch", "--quiet", "main")
        return packaged

    def test_selects_application_merges_in_history_order(self):
        self.add_pull(11, self.newer, [{"filename": "src/new.cpp"}])
        self.assertEqual(plan(self.config, self.event), [{"tag": "v1.2.3-0.rc.3", "revision": None}])
        self.add_pull(10, self.older, [{"filename": "old.cpp", "previous_filename": "src/old.cpp"}])
        self.assertEqual([entry["tag"] for entry in plan(self.config, self.event)],
                         ["v1.2.3-0.rc.2", "v1.2.3-0.rc.3"])

    def test_skips_workflow_only_and_other_branch(self):
        self.add_pull(10, self.older, [{"filename": ".github/workflows/test.yml"}])
        self.add_pull(11, self.newer, [{"filename": "LICENSE"}], branch="other")
        self.assertEqual(plan(self.config, self.event), [])
        branch = self.event | {"GITHUB_REF_NAME": "other"}
        self.assertEqual(plan(self.config, branch), [{"tag": "v1.2.3-0.rc.3.11", "revision": None}])

    def test_recovers_old_drafts_even_without_visible_pull(self):
        packaged = self.reserve_newer()
        self.releases = [{"tag_name": "v1.2.3-0.rc.3", "draft": True}]
        self.assertEqual(plan(self.config, self.event), [{"tag": "v1.2.3-0.rc.3", "revision": packaged}])
        self.releases[0]["draft"] = False
        self.assertEqual(plan(self.config, self.event), [])

    def test_only_the_owning_branch_recovers_a_suffixed_reservation(self):
        tag = "v1.2.3-0.rc.3.11"
        packaged = self.reserve_newer(tag)
        self.add_pull(11, self.newer, [{"filename": "src/main.cpp"}], branch="integration")
        self.pulls.clear()
        self.assertEqual(plan(self.config, self.event), [])
        branch = self.event | {"GITHUB_REF_NAME": "integration"}
        self.assertEqual(plan(self.config, branch), [{"tag": tag, "revision": packaged}])
        self.assertEqual(plan(self.config, self.event | {"GITHUB_REF_NAME": "other"}), [])

    def test_rejects_reserved_tag_with_unrelated_change(self):
        git("switch", "--quiet", "--detach", self.newer)
        Path("app.spec").write_text("Version:    1.2.3\nRelease:    0.rc.3\n")
        Path("app.pro").write_text("REL = 0.rc.3\n")
        Path(" app.spec").touch()
        packaged = self.commit(f"Package PR #11 from {self.newer}")
        git("tag", "v1.2.3-0.rc.3", packaged)
        git("switch", "--quiet", "main")
        with self.assertRaisesRegex(ValueError, "outside RPM packaging"):
            plan(self.config, self.event)

    def test_rejects_reserved_tag_with_different_blob_line_endings(self):
        git("switch", "--quiet", "--detach", self.newer)
        Path("app.spec").write_bytes(b"Version:    1.2.3\r\nRelease:    0.rc.3\r\n")
        Path("app.pro").write_text("REL = 0.rc.3\n")
        packaged = self.commit(f"Package PR #11 from {self.newer}")
        git("tag", "v1.2.3-0.rc.3", packaged)
        git("switch", "--quiet", "main")
        with self.assertRaisesRegex(ValueError, "does not match the expected packaging"):
            plan(self.config, self.event)

    def test_canonical_packaging_for_realigned_version_files(self):
        Path("app.spec").write_text("Version:    1.2.3\nRelease: 1\n")
        Path("app.pro").write_text("REL   = 1 # stable RPM\n")
        revision = self.commit("Realign release fields")
        files = workflow["release_files"](self.config, revision, "0.rc.4")
        self.assertEqual([file["content"] for file in files], [
            "Version:    1.2.3\nRelease:    0.rc.4\n",
            "REL = 0.rc.4\n",
        ])

    def test_packaging_changes_only_the_declared_version_files(self):
        files = workflow["release_files"](self.config, self.newer, "0.rc.3")
        self.assertEqual([(file["path"], file["content"]) for file in files], [
            ("app.spec", "Version:    1.2.3\nRelease:    0.rc.3\n"),
            ("app.pro", "REL = 0.rc.3\n"),
        ])
        config = self.config | {"qmake_project": ""}
        self.assertEqual(len(workflow["release_files"](config, self.newer, "0.rc.3")), 1)


if __name__ == "__main__":
    unittest.main()
