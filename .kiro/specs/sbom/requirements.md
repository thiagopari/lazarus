# Requirements: sbom (wave 4)

The EU Cyber Resilience Act asks makers to know what ships in a product and to
report exploited vulnerabilities. This wave lists what the hector_mapping node
loads at start-up in each image and what is known to be vulnerable in it.
*Closure*: the shared libraries `ldd` reports for the node binary, plus the
binary's own package where dpkg owns it. *Image*: Noetic (`lazarus-kiro/ros1`),
Jazzy (`lazarus-kiro/ros2`), Jazzy patched (`lazarus-kiro/jazzy-hector:patched`,
the Jazzy image after `apt-get upgrade`).

## R1 Closure

1. WHEN `python -m lazarus.sbom <image> <node-binary> <ubuntu-version> <out.json>`
   runs, THE SYSTEM SHALL run `ldd` on the binary inside the image and map each
   resolved library path to its owning dpkg package, version and source package.
2. THE SYSTEM SHALL list a library that no dpkg package owns as unowned, in the
   output, and not drop it silently.
3. THE SYSTEM SHALL NOT count libraries opened with `dlopen` (for example RMW
   plug-ins); the README SHALL say so.

## R2 SBOM

1. THE SYSTEM SHALL write the output as CycloneDX 1.5 JSON, one `library`
   component per package, with a `pkg:deb/ubuntu/<name>@<version>` purl.
2. THE SYSTEM SHALL add the vulnerability findings to the same file under
   `vulnerabilities`, each with an `affects` reference to its component.

## R3 Vulnerabilities

1. THE SYSTEM SHALL query OSV.dev (`/v1/querybatch`, then `/v1/vulns/<id>`) for
   each source package and version in two ecosystems: `Ubuntu:<ver>:LTS` and
   `Ubuntu:Pro:<ver>:LTS`.
2. THE SYSTEM SHALL read the CISA KEV catalogue from a downloaded JSON file and
   flag every CVE in it (`exploited: true`). The file is downloaded by
   `--fetch-kev`, never by tests.
3. THE SYSTEM SHALL classify each CVE once per package as exactly one of:
   - `fixed-free`: the free LTS feed lists a fixed version newer than the
     installed one, so a free update exists;
   - `fixed-pro`: no such free fix, but the Pro feed has one;
   - `no-fix`: neither feed has a fix.
4. THE SYSTEM SHALL compare versions with dpkg semantics (`dpkg
   --compare-versions` is not available offline; the code SHALL implement the
   Debian ordering).
5. A record whose installed version is already at or above the fixed version
   SHALL NOT be reported (OSV returns it only for affected versions, but the
   code SHALL check).

## R4 Tests

1. Tests SHALL run offline on fixture JSON: the classifier, the version
   comparison, the CycloneDX shape and the KEV flag. No network in tests.

## R5 Runs

1. THE SYSTEM SHALL be run on the three images, writing
   `reports/sbom_noetic.json`, `reports/sbom_jazzy.json`,
   `reports/sbom_jazzy_patched.json`, and a summary `reports/sbom.md`.
2. Packages without an OSV feed (ROS packages, built workspace code) SHALL be
   named as not covered in the README.
