import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github/actions/plan-candidates"))
import stable
from plan import git


class StablePlanTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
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
        self.config = {"spec": "app.spec", "qmake_project": "app.pro", "spec_release_spaces": 4}
        self.candidate = "v1.2.3-0.rc.10"
        self.env = {
            "GITHUB_REPOSITORY": "example/app", "CANDIDATE_TAG": self.candidate,
            "PREVIEW": "true", "GITHUB_STEP_SUMMARY": "summary.md",
            "GITHUB_REF_NAME": "v1.2.3-1",
        }
        self.source = self.package("1", "Merged app change")
        git("switch", "--quiet", "--detach", self.source)
        self.revision = self.package("0.rc.10", "Package PR #9")
        git("tag", self.candidate, self.revision)
        git("switch", "--quiet", "main")
        self.release = {"draft": False, "prerelease": True}
        self.notes_fields = None
        api = patch.object(stable, "api", side_effect=self.api)
        api.start()
        self.addCleanup(api.stop)

    def package(self, release, message):
        Path("app.spec").write_text(f"Version:    1.2.3\nRelease:    {release}\n")
        Path("app.pro").write_text(f"VER = 1.2.3\nREL = {release}\n")
        git("add", "app.spec", "app.pro")
        git("commit", "--quiet", "--allow-empty", "-m", message)
        return git("rev-parse", "HEAD")

    def api(self, repo, path, *, payload=None, paginate=False):
        self.assertEqual(repo, "example/app")
        if path == f"releases/tags/{self.candidate}":
            return self.release
        if path.startswith("commits/refs/tags/"):
            return {"sha": git("rev-parse", path.removeprefix("commits/") + "^{commit}")}
        if path == "git/matching-refs/tags/v1.2.3-1":
            return [{"ref": ref} for ref in git("tag", "--list", "v1.2.3-1", "--format=%(refname)").splitlines()]
        if path == "releases?per_page=100":
            self.assertTrue(paginate)
            return [
                {"draft": False, "prerelease": False, "tag_name": "v1.2.2-10"},
                {"draft": True, "prerelease": False, "tag_name": "v1.2.3-1"},
                {"draft": False, "prerelease": True, "tag_name": "v1.2.3-0.rc.9"},
            ]
        if path == "releases/generate-notes":
            self.notes_fields = payload
            return {"body": "Release notes"}
        self.fail(f"Unexpected API path {path}")

    def test_preview_uses_previous_stable_without_creating_objects(self):
        self.assertEqual(stable.promote(self.config, self.env), ("v1.2.3-1", None))
        self.assertEqual(self.notes_fields, {
            "tag_name": "v1.2.3-1", "target_commitish": self.revision, "previous_tag_name": "v1.2.2-10",
        })
        self.assertIn("Release notes", Path("summary.md").read_text())

    def test_promote_updates_both_packaging_files(self):
        self.env["PREVIEW"] = "false"
        with patch.object(stable, "package_commit", return_value="stable-sha") as create:
            self.assertEqual(stable.promote(self.config, self.env), ("v1.2.3-1", "stable-sha"))
        _, parent, files, _ = create.call_args.args
        self.assertEqual(parent, self.revision)
        self.assertEqual({file["path"]: file["content"] for file in files}, {
            "app.spec": "Version:    1.2.3\nRelease:    1\n",
            "app.pro": "VER = 1.2.3\nREL = 1\n",
        })

    def test_retry_reuses_verified_stable_tag(self):
        git("switch", "--quiet", "--detach", self.revision)
        promoted = self.package("1", f"Promote {self.candidate}")
        git("tag", "v1.2.3-1", promoted)
        git("switch", "--quiet", "main")
        self.env["PREVIEW"] = "false"
        self.assertEqual(stable.promote(self.config, self.env), ("v1.2.3-1", promoted))

    def test_rejects_unrelated_existing_stable_tag(self):
        git("tag", "v1.2.3-1", self.source)
        with self.assertRaisesRegex(ValueError, "expected source commit"):
            stable.promote(self.config, self.env)

    def test_rejects_candidate_without_published_prerelease(self):
        self.release["draft"] = True
        with self.assertRaisesRegex(ValueError, "published prerelease"):
            stable.promote(self.config, self.env)

    def test_manual_tag_must_match_pushed_source_and_packaging(self):
        git("tag", "v1.2.3-1", self.source)
        self.assertEqual(stable.pushed_tag(self.config, self.env), ("v1.2.3-1", self.source))
        self.package("1", "Subsequent commit")
        with self.assertRaisesRegex(ValueError, "pushed revision"):
            stable.pushed_tag(self.config, self.env)

    def test_legacy_toeterm_manual_candidate(self):
        git("switch", "--quiet", "--detach", self.revision)
        self.env["GITHUB_REF_NAME"] = self.candidate
        with self.assertRaisesRegex(ValueError, "Unexpected RPM release tag"):
            stable.pushed_tag(self.config, self.env)
        self.config["allow_extended_manual_tags"] = True
        self.assertEqual(stable.pushed_tag(self.config, self.env), (self.candidate, self.revision))
