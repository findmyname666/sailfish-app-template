"""Validate pushed RPM tags and prepare stable releases from published candidates."""

import json
import os
from pathlib import Path
import re
import subprocess

from plan import CONFIG, api, git, package_commit, read_file, release_files, verify_package


VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
STABLE = re.compile(rf"v({VERSION})-([1-9][0-9]*)")
PUSHED_CANDIDATE = re.compile(rf"v({VERSION})-(0\.rc\.[0-9]+(?:\.[0-9]+)*)")


def verify_fields(config, revision, tag):
    version, release = tag[1:].split("-", 1)
    spec = read_file(revision, config["spec"])
    fields = [
        (spec, r"Version:", version),
        (spec, r"Release:", release),
    ]
    if project := config.get("qmake_project"):
        qmake = read_file(revision, project)
        fields.extend([
            (qmake, r"VER[ \t]*=", version),
            (qmake, r"REL[ \t]*=", release),
        ])
    for content, field, expected in fields:
        values = re.findall(rf"^{field}[ \t]*([^\s#]+)[ \t]*(?:#[^\n]*)?$", content, re.M)
        if values != [expected]:
            raise ValueError(f"{field} in the packaging does not match {tag}")


def tag_commit(repo, tag):
    revision = api(repo, f"commits/refs/tags/{tag}")["sha"]
    if git("rev-parse", f"refs/tags/{tag}^{{commit}}") != revision:
        raise ValueError(f"{tag} changed after checkout")
    return revision


def pushed_tag(config, env):
    tag = env["GITHUB_REF_NAME"]
    stable = STABLE.fullmatch(tag)
    extended = config.get("allow_extended_manual_tags", False)
    if not ((stable and (stable[2] == "1" or extended))
            or (extended and PUSHED_CANDIDATE.fullmatch(tag))):
        raise ValueError("Unexpected RPM release tag")
    revision = tag_commit(env["GITHUB_REPOSITORY"], tag)
    if revision != git("rev-parse", "HEAD"):
        raise ValueError("The tag no longer points to the pushed revision")
    verify_fields(config, revision, tag)
    return tag, revision


def previous_stable(repo, version):
    target = tuple(map(int, version.split(".")))
    previous = []
    for release in api(repo, "releases?per_page=100", paginate=True):
        if release["draft"] or release["prerelease"]:
            continue
        if match := STABLE.fullmatch(release["tag_name"]):
            key = tuple(map(int, match[1].split(".")))
            if key < target:
                previous.append((key, int(match[2]), release["tag_name"]))
    return max(previous)[2] if previous else None


def promote(config, env):
    repo = env["GITHUB_REPOSITORY"]
    candidate = env["CANDIDATE_TAG"]
    suffix = r"(?:\.[0-9]+)?" if config.get("allow_candidate_suffix") else ""
    match = re.fullmatch(rf"v({VERSION})-0\.rc\.[0-9]+{suffix}", candidate)
    if not match:
        raise ValueError("Enter a published RPM candidate tag such as v1.2.3-0.rc.10")
    release = api(repo, f"releases/tags/{candidate}")
    if release["draft"] or not release["prerelease"]:
        raise ValueError("The candidate must be a published prerelease")

    revision = tag_commit(repo, candidate)
    verify_fields(config, revision, candidate)
    source = revision
    subject = git("show", "-s", "--format=%s", revision)
    if subject.startswith("Package PR #") or not config.get("allow_direct_candidates"):
        source = git("rev-parse", f"{revision}^")
        verify_package(config, source, candidate, revision)
    if subprocess.run(["git", "merge-base", "--is-ancestor", source, "HEAD"]).returncode != 0:
        raise ValueError("The candidate source must belong to the default branch history")

    version = match[1]
    tag = f"v{version}-1"
    refs = api(repo, f"git/matching-refs/tags/{tag}")
    stable = None
    if any(entry["ref"] == f"refs/tags/{tag}" for entry in refs):
        stable = tag_commit(repo, tag)
        verify_package(config, revision, tag, stable)

    if env["PREVIEW"] == "true":
        fields = {"tag_name": tag, "target_commitish": stable or revision}
        if previous := previous_stable(repo, version):
            fields["previous_tag_name"] = previous
        notes = api(repo, "releases/generate-notes", payload=fields)
        with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
            print(f"## Preview of {tag}\n\nCandidate `{candidate}` at `{revision}`\n\n"
                  f"{notes['body']}", file=summary)
        return tag, None

    if stable is None:
        files = release_files(config, revision, "1")
        stable = package_commit(repo, revision, files, f"Promote {candidate} to {tag}")
    return tag, stable


if __name__ == "__main__":
    config = json.loads(Path(CONFIG).read_text())
    mode = os.environ["RELEASE_MODE"]
    if mode == "promote":
        tag, revision = promote(config, os.environ)
    elif mode == "tag":
        tag, revision = pushed_tag(config, os.environ)
    else:
        raise ValueError(f"Unknown release mode: {mode}")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print(f"tag={tag}\nrevision={revision or ''}", file=out)
        print("config=" + json.dumps(config, separators=(",", ":")), file=out)
