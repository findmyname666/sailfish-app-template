# Sailfish App Template

A starter Qt Quick app and shared RPM build workflow for Sailfish OS.

1. Use **Use this template** to create an app repository.
2. Replace `harbour-starter`, the display name and the Sailjail identity (`OrganizationName=org.example` and `ApplicationName=Starter`). Update filenames, icon paths and CI package paths to match.
3. Set the SDK targets and required RPM files in `.github/workflows/ci.yml`. Build with `sfdk build` locally and run `sfdk check` if submitting to Harbour.
4. Install the generated RPM on a Sailfish device and verify that the app launches from the app grid.

The reusable build requires a spec at `rpm/<name>.spec` with literal `Name`, `Version` and `Release` values, plus JSON targets. Each target has an architecture, SDK version, digest and upload flag. Use one upload target per architecture for a given artifact prefix. The workflow builds from the caller's exact Git revision. It verifies RPM metadata, required files and optional Sailjail permissions. SDK images are digest-pinned and run on GitHub-hosted runners.

Existing apps can call `.github/workflows/build-rpm.yml` at a pinned commit and keep their app tests.

## GitHub releases

Apps can call `.github/workflows/publish-release.yml` at a pinned commit after their
release builds pass. Pass the exact source SHA, existing RPM tag, spec path,
package name, artifact prefix, and space-separated architectures to ship. The
publisher checks the tag and expected RPMs, packages the source, generates
checksums and release notes, and publishes from a draft. The calling job grants
`contents: write`. Keep release triggers, tag creation, and admin checks for
stable promotion in the app repository.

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
signed RPM provenance. An existing app can set `history_markers` to release
files used before migration so earlier unpublished candidates remain eligible.
The caller grants `contents: write`, `pull-requests: read`, `id-token: write`,
and `attestations: write`. The publication and signing jobs use separate
permissions, and signing runs only when enabled.

### RPM provenance v1

The RPM build uses the `revision` of the release `tag` in the specified
`repository`. The provenance identifies that source as a resolved dependency
and records the workflow invocation that produced the RPM. Attestations use
SLSA v1 and can be verified with `gh attestation verify` and the app’s
repository. The signer is the template’s `.github/workflows/attest-rpm.yml`.
