# Sailfish App Template

A starter Qt Quick app and shared GitHub Actions workflows for Sailfish OS.

1. Use **Use this template** to create an app repository.
2. Replace `harbour-starter`, the display name and the Sailjail identity (`OrganizationName=org.example` and `ApplicationName=Starter`). Update filenames, icon paths and CI package paths to match.
3. Set the SDK targets and required RPM files in `.github/sailfish-release.json`. Build with `sfdk build` locally and run `sfdk check` if submitting to Harbour.
4. Install the generated RPM on a Sailfish device and verify that the app launches from the app grid.

The reusable build requires a spec at `rpm/<name>.spec` with literal `Name`, `Version` and `Release` values, plus JSON targets. Each target has an architecture, SDK version, digest and upload flag. Use one upload target per architecture for a given artifact prefix. The workflow builds from the caller's exact Git revision. It verifies RPM metadata, required files and optional Sailjail permissions. SDK images are digest-pinned and run on GitHub-hosted runners.

Apps can call `.github/workflows/check-app.yml` at a pinned template commit.
Name the caller job `checks` to get the required check names `checks / test`
and `checks / RPM builds`. CI and releases read the same test command, SDK
targets, required package files, and expected Sailjail permissions.

## GitHub releases

Apps can call `.github/workflows/publish-release.yml` at a pinned commit after their
release builds pass. Pass the exact source SHA, existing RPM tag, spec path,
package name, artifact prefix, and space-separated architectures to ship. The
publisher checks the tag and expected RPMs, packages the source, generates
checksums and release notes, and publishes from a draft. The calling job grants
`contents: write`. The app repository defines the triggers and grants the
permissions each caller needs.

The [Sailfish app development skill](skills/sailfish-app-dev/SKILL.md) covers bootstrapping and auditing apps.

## Automatic prereleases

Call `.github/workflows/release-candidates.yml` at a commit SHA on branch pushes.
Use `preview: true` for a manual preview. The workflow finds merged PRs in
first-parent order and releases changes to paths named in
`.github/sailfish-release.json`. Entries ending in a slash cover a directory.
A candidate uses the RPM version and the source commit’s first-parent count.
On a non-default branch the tag also includes the PR number. Unpublished
candidate tags are retried on later pushes. Merge only the paths you want
to release and increment the RPM version before the next stable release cycle.

The configuration declares `package`, `spec`, `paths`, `targets`, and the
`architectures` to ship. Optional fields include `qmake_project` to update its
literal `REL` assignment, `spec_release_spaces` to match an existing RPM
promotion format (default one), `test_command` to run with a read-only token,
`sailjail_permissions`, newline-separated `required_paths`, and `attest` for
signed RPM source attestations. An existing app can set `history_markers` to release
files used before migration so earlier unpublished candidates remain eligible.
The caller grants `contents: write`, `pull-requests: read`, `id-token: write`,
and `attestations: write`. The publication and signing jobs use separate
permissions, and signing runs only when enabled.

## Stable releases

A caller can invoke `.github/workflows/release-stable.yml` from two triggers.
Grant the calling job `contents: write`, `id-token: write`, and
`attestations: write`. The shared workflow only signs RPMs when `attest` is set.

- On `workflow_dispatch`, pass the published candidate tag and a boolean
  `preview` that defaults to true. Only repository administrators can run or
  rerun promotion from the default branch. The candidate must belong to that
  branch's history. A preview generates notes without making repository
  changes. An approved run prepares RPM release `1`, creates or verifies the
  stable tag, then rebuilds and publishes it.
- On a tag push, omit the inputs. The workflow verifies the pushed commit and
  its RPM version and release fields before rebuilding and publishing. The
  default tag format is `v<version>-1`.

Existing apps can set `allow_candidate_suffix` for historical candidate tags
with a PR number suffix, `allow_direct_candidates` for prereleases that lack
a separate packaging commit, and `allow_extended_manual_tags` for manual
tags matching a positive RPM release other than `1` or an RPM prerelease.
Keep any GitHub tag rulesets that restrict who may push release tags.

### RPM release source v1

The custom predicate type is
`https://github.com/findmyname666/sailfish-app-template/blob/main/README.md#rpm-release-source-v1`.
It records which source commit the release RPMs were built from. GitHub signs
one statement with the RPM filename and SHA-256 digest for every configured
release architecture. Before signing, the workflow confirms that the tag
resolves to the built commit.

| Predicate field | Value |
| --- | --- |
| `repository` | HTTPS URL of the app repository |
| `tag` | Short release tag, such as `v0.1.0-0.rc.12` |
| `revision` | Full commit SHA used to build the RPMs |
| `invocation` | Optional URL of the workflow run attempt |

Download the signed bundle before verifying it. GitHub’s attestation lookup
rejects this custom predicate as an API filter, so pass the predicate type
when verifying the local bundle.
Compare the signed repository, tag, and revision against the release you
intend to use.

```bash
repo=OWNER/APP
tag=v0.1.0-0.rc.12
rpm=APP-0.1.0-0.rc.12.aarch64.rpm
revision=$(gh api "repos/$repo/commits/refs/tags/$tag" --jq .sha)
predicate=https://github.com/findmyname666/sailfish-app-template/blob/main/README.md#rpm-release-source-v1

digest=$(sha256sum -- "$rpm")
gh attestation download "$rpm" --repo "$repo" &&
gh attestation verify "$rpm" --repo "$repo" --bundle "sha256:${digest%% *}.jsonl" \
  --signer-workflow findmyname666/sailfish-app-template/.github/workflows/attest-rpm.yml \
  --predicate-type "$predicate" --format json |
  jq -e --arg repository "https://github.com/$repo" --arg tag "$tag" --arg revision "$revision" '
    any(.[]; .verificationResult.statement.predicate
      | .repository == $repository and .tag == $tag and .revision == $revision)
  '
```
