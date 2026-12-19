---
name: sailfish-app-dev
description: Bootstrap native Sailfish OS apps or audit existing Sailfish Qt Quick apps for SDK compatibility, RPM packaging, Sailjail permissions, and GitHub CI and release conventions.
---

# Sailfish app development

Use the [Sailfish app template](https://github.com/findmyname666/sailfish-app-template) for a new app. For an existing app, inventory the launcher, app ID, RPM spec, resource paths, permissions, SDK targets, and release triggers before proposing changes.

## Bootstrap

- Choose a package identifier and Sailjail organization and application names before the first release. Update the qmake target, RPM Name and Source0, desktop Exec and Icon, resource directories, and CI package paths together.
- Build the minimal launcher with the app's primary SDK target before adding features. Read the actual SDK and Silica imports before using Qt or QML APIs from a desktop Qt build.
- Choose architectures and the minimum Sailfish version based on supported devices. Set the build matrix and upload targets in the app's `.github/sailfish-release.json`. Pin the shared workflow and SDK images to immutable revisions.
- Add a fast app test job before RPM builds when there is logic to test. Declare required package paths and only grant Sailjail permissions used by the app.

## Audit

- Preserve app identity, package upgrade ordering, settings locations, supported SDK targets, and release asset names. Evaluate a workflow migration independently from a package rename. Check GitHub rulesets for exact CI job names before changing the workflow structure.
- Verify the launcher, QML, icons, translations, license and any data or audio in the finished RPM. Run `sfdk check` if Harbour submission is intended. Record restrictions or explicit permissions with [Harbour](https://docs.sailfishos.org/Develop/Apps/Harbour/) and [Sailjail](https://docs.sailfishos.org/Develop/Apps/Application_Permissions/) guidance.
- Keep release triggers and admin authorization in the app. Pin the template’s reusable prerelease workflow and configure the app’s watched paths, version files, test command, and RPM targets in `.github/sailfish-release.json`. Use the shared publisher for stable releases. For projects using automatic RCs, publish only application or packaging changes and compare notes with the previous candidate on the same history. Stable promotion should start from a tested candidate, support preview, and compare with the previous stable release. The first stable release gets cumulative notes. Ship RPMs and checksums with matching source.
- On a Sailfish device, install or upgrade the RPM, launch from the app grid, check settings retention, and exercise the app-specific device feature. Report which checks used a host, SDK, emulator, or actual phone.
