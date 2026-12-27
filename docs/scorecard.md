# OpenSSF Scorecard: measurement record and target

## Result

| Item | Value |
|---|---|
| Score | **5.2 out of 10 (provisional)** |
| Target | **at least 6.0, measured locally, before publication** |
| Date | 2026-12-24 |
| Tool | OpenSSF Scorecard v5.7.0 (commit d7552fb3), download checked against the official checksum list |
| Measured state | snapshot of the public version, built from main branch commit 3e01ce48 (snapshot commit 8c3a8557) |
| Command | `scorecard --local=TARGET --show-details --format=json`, in an environment without network access; TARGET is the snapshot folder |

The tool exited with code 1 because the fuzzing check cannot run without network access.

## Checks

| Check | Score | Note |
|---|---|---|
| Binary-Artifacts | 10 | no binaries found |
| License | 9 | license file detected, but not recognised as an FSF or OSI license |
| Security-Policy | 4 | `SECURITY.md` found, but it contains no link or mail address |
| Pinned-Dependencies | 3 | two container images in `plattformen/messcontainer/Dockerfile` are not pinned by hash |
| Dependency-Update-Tool | 0 | no update tool configured |
| SAST | 0 | no static analysis tool detected |
| Vulnerabilities | 10 | **not reliable**: without network access no vulnerability database was reachable |
| Fuzzing | not measured | needs network access |
| Dangerous-Workflow | not measured | no workflows found |
| Packaging | not measured | no publishing workflow detected |
| Token-Permissions | not measured | no tokens found |

## Limits

- This is a local measurement. Checks that need the hosting service, such as branch protection, code review, maintenance and signed releases, are missing entirely.
- The score measured on the published repository will differ. It has to be measured once again with `--repo` after publication.

## Next steps towards the target

These steps are not done yet:

- Pin the two container images by hash.
- Link the reporting channel in `SECURITY.md`.
