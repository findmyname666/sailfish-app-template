"""Plan unpublished Sailfish candidates in first-parent order."""

import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode


CONFIG = ".github/sailfish-release.json"
CANDIDATE = re.compile(r"v\d+\.\d+\.\d+-0\.rc\.\d+(?:\.\d+)?")
BOT = {
    "name": "github-actions[bot]",
    "email": "41898282+github-actions[bot]@users.noreply.github.com",
}


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def api(repo, path, *, payload=None, paginate=False):
    command = ["gh", "api", f"repos/{repo}/{path}"]
    if paginate:
        pages = json.loads(subprocess.check_output(
            [*command, "--paginate", "--slurp"], text=True
        ))
        return [item for page in pages for item in page]
    if payload is not None:
        return json.loads(subprocess.check_output(
            [*command, "--input", "-"], input=json.dumps(payload), text=True
        ))
    return json.loads(subprocess.check_output(command, text=True))


def installed_history(head, markers):
    history = []
    for revision in git("rev-list", "--first-parent", head).splitlines():
        installed = any(subprocess.run(
            ["git", "cat-file", "-e", f"{revision}:{path}"],
            stderr=subprocess.DEVNULL,
        ).returncode == 0 for path in (CONFIG, *markers))
        if not installed:
            break
        history.append(revision)
    return list(reversed(history))


def changes_app(repo, number, paths):
    changes = api(repo, f"pulls/{number}/files?per_page=100", paginate=True)
    return any(
        name.startswith(path) if path.endswith("/") else name == path
        for change in changes
        for name in (change["filename"], change.get("previous_filename", ""))
        for path in paths
    )


def read_file(revision, path):
    return subprocess.check_output(["git", "show", f"{revision}:{path}"], text=True)


def release_files(config, revision, release):
    spacing = " " * config.get("spec_release_spaces", 1)
    fields = {config["spec"]: (r"^Release:[ \t]*\S+[ \t]*$", f"Release:{spacing}")}
    if project := config.get("qmake_project"):
        fields[project] = (r"^REL[ \t]*=[ \t]*[^\s#]+[ \t]*(?:#[^\n]*)?$", "REL = ")
    files = []
    for path, (field, prefix) in fields.items():
        content = read_file(revision, path)
        updated, count = re.subn(
            field, lambda _: prefix + release, content, flags=re.M
        )
        if count != 1:
            raise ValueError(f"Expected one release field in {path} at {revision}")
        mode = git("ls-tree", revision, "--", path).split()[0]
        if mode not in ("100644", "100755"):
            raise ValueError(f"Expected a regular version file at {path}")
        files.append({"path": path, "mode": "100644", "type": "blob", "content": updated})

    return files


def verify_package(config, revision, tag, packaged):
    parents = git("rev-list", "--parents", "-n", "1", packaged).split()
    if parents != [packaged, revision]:
        raise ValueError(f"{tag} does not package its expected source commit")
    changed_paths = subprocess.check_output(
        ["git", "diff", "--name-only", "-z", "--no-renames", revision, packaged], text=True
    )
    changes = set(changed_paths.split("\0")) - {""}
    files = release_files(config, revision, tag.split("-", 1)[1])
    if not changes.issubset({file["path"] for file in files}):
        raise ValueError(f"{tag} changes files outside RPM packaging")
    for file in files:
        path = file["path"]
        mode = git("ls-tree", packaged, "--", path).split()[0]
        actual = subprocess.check_output(["git", "show", f"{packaged}:{path}"])
        if mode != file["mode"] or actual != file["content"].encode("utf-8"):
            raise ValueError(f"{path} does not match the expected packaging for {tag}")


def prepare_package(config, repo, revision, tag, number, preview):
    files = release_files(config, revision, tag.split("-", 1)[1])
    if preview:
        return None
    return package_commit(repo, revision, files, f"Package PR #{number} from {revision}")


def package_commit(repo, revision, files, message):
    tree = api(repo, "git/trees", payload={
        "base_tree": git("rev-parse", f"{revision}^{{tree}}"),
        "tree": files,
    })["sha"]
    identity = {**BOT, "date": git("show", "-s", "--format=%cI", revision)}
    return api(repo, "git/commits", payload={
        "tree": tree, "parents": [revision], "message": message,
        "author": identity, "committer": identity,
    })["sha"]


def reserved_tags():
    """Index existing candidate tags by their sole source parent."""
    output = git("for-each-ref", "--format=%(refname:lstrip=2) %(objectname) %(parent) %(subject)",
                 "refs/tags/v*-0.rc.*")
    reservations = {}
    for line in output.splitlines():
        match = re.fullmatch(r"(\S+) (\w+) (\w+) Package PR #\d+ .+", line)
        if match and CANDIDATE.fullmatch(match[1]):
            tag, packaged, parent = match.groups()
            reservations.setdefault(parent, {})[tag] = packaged
    return reservations


def base_tag(revision, config):
    spec = read_file(revision, config["spec"])
    match = re.search(r"^Version:[ \t]+(\d+\.\d+\.\d+)[ \t]*$", spec, re.M)
    if not match:
        raise ValueError(f"Expected a numeric RPM Version at {revision}")
    height = git("rev-list", "--first-parent", "--count", revision)
    return f"v{match[1]}-0.rc.{height}"


def find_branch_reservation(repo, branch, revision, base, reservations, published):
    prefix = f"{base}."
    for tag in reservations:
        if tag in published or not tag.startswith(prefix):
            continue
        # The PR list can lag behind the tag. A direct lookup still proves which
        # branch owns the suffix and prevents another branch from claiming it.
        number = tag.removeprefix(prefix)
        pull = api(repo, f"pulls/{number}")
        if (pull["merged_at"] and pull["merge_commit_sha"] == revision
                and pull["base"]["ref"] == branch):
            return tag
    return None


def plan(config, env):
    repo = env["GITHUB_REPOSITORY"]
    branch = env["GITHUB_REF_NAME"]
    default = env["DEFAULT_BRANCH"]
    preview = env["PREVIEW"] == "true"
    history = installed_history(env["GITHUB_SHA"], config.get("history_markers", []))
    if not history:
        return []
    candidate_refs = reserved_tags()
    published = {entry["tag_name"] for entry in api(repo, "releases?per_page=100", paginate=True)
                 if not entry["draft"]}
    query = urlencode({"base": branch, "state": "closed", "per_page": 100})
    merged = {pr["merge_commit_sha"]: pr["number"] for pr in api(repo, f"pulls?{query}", paginate=True)
              if pr["merged_at"] and pr["base"]["ref"] == branch}

    packages = []
    for revision in history:
        reservations = candidate_refs.get(revision, {})
        number = merged.get(revision)
        if not reservations and not number:
            continue
        base = base_tag(revision, config)
        if branch == default and base in reservations:
            tag = base
        elif number and f"{base}.{number}" in reservations:
            tag = f"{base}.{number}"
        elif not number:
            tag = find_branch_reservation(repo, branch, revision, base, reservations, published)
        else:
            tag = None

        if tag:
            if tag in published:
                continue
            packaged = reservations[tag]
            verify_package(config, revision, tag, packaged)
        elif number and changes_app(repo, number, config["paths"]):
            # A branch release uses its PR number to avoid a default-branch collision.
            tag = base
            if branch != default or git("tag", "--list", base, base.replace("-0.rc.", "-rc.")):
                tag = f"{base}.{number}"
            if tag in published:
                continue
            if git("tag", "--list", tag):
                raise ValueError(f"{tag} is already reserved for another source commit")
            packaged = prepare_package(config, repo, revision, tag, number, preview)
        else:
            continue
        packages.append({"tag": tag, "revision": packaged})
    return packages


if __name__ == "__main__":
    config = json.loads(Path(CONFIG).read_text())
    packages = plan(config, os.environ)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print("config=" + json.dumps(config, separators=(",", ":")), file=out)
        print("packages=" + json.dumps(packages, separators=(",", ":")), file=out)
    if os.environ["PREVIEW"] == "true":
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
            print("## Prerelease preview\n", file=summary)
            for package in packages:
                print(f"- `{package['tag']}`", file=summary)
            if not packages:
                print("No unpublished candidates for this branch.", file=summary)
