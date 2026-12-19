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
