# Backend delivery validation

Verified locally on 11 December 2026 using Docker Desktop and real PostgreSQL databases.
The tested source was a clean export of commit `0c3bbcb` plus the backend/shared
infrastructure fixes accompanying this note. Report, backlog, architecture, frontend
and optional export/build-tool edits were excluded from that test checkout.

## Results

| Check | Result |
|---|---|
| Clean backend Compose build and healthy startup | Passed: five services, five databases and HTTPS gateway |
| Unit tests | 310 passed: Account 61, Ownership 110, Monsters 28, Encounter 80, Historian 31 |
| Ruff | Passed |
| Bandit (`-r app -ll`) | No findings in any service |
| Runtime dependency audit | No known vulnerabilities; all five services use the same pinned runtime requirements |
| OpenAPI | All six specifications valid, including gateway references |
| Compose configuration | Valid |
| CI documentation copy | Identical to `.github/workflows/ci.yml` |
| Bruno component tests | Account 61, Ownership 44, Monsters 14, Historian 22 requests passed |
| Bruno gateway tests | 66 integration and 9 public Monsters requests passed |
| Gateway smoke assertions | Local Python equivalent of the CI assertions passed, including empty collection, one chosen starter, IVs, auth failures and blocked internal routes |
| Durable completion | Saved win survived Encounter restart while Ownership/Historian were unavailable; one reward and one history entry after recovery; repeated resolve refused |
| Certificate preflight | A directory at an expected secret-file path is rejected before certificate generation; fixture preserved |
| Locust | 20 users, 60 seconds, verified TLS; CSV recorded 929 requests, zero failures, aggregate p95 400 ms |
| Docker Scout | Zero fixable HIGH/CRITICAL findings in all six built backend images: Account, Ownership, Monsters, Encounter, Historian and gateway |

The Bruno JSON export contains 207 unique collection requests. Component and gateway
runs execute the nine public Monsters requests twice, for 216 executed requests.
Local logs, scan SARIF files and the isolated checkout are under ignored
`tmp/backend-merge/`. Performance figures describe this local short run, not a
production capacity guarantee. Image and dependency findings are time dependent.

## Scope and limits

The gateway now resolves changed Docker service addresses after restart/recreation,
while retaining certificate verification. The CI smoke test now expects an empty
collection followed by one chosen starter. Integration tests exclude component-only
internal reward fixtures. Internal API specifications describe the actual runtime:
TLS and gateway isolation are implemented; service caller authentication is not.

The existing committed 27-monster catalogue, artwork and chosen-starter behaviour
are included. No new frontend changes accompany these fixes. The frontend image
was not rebuilt or security-cleared as part of this backend validation. Report,
backlog, architecture and miscellaneous documentation/tool edits remain held for
their owners' review; this note does not certify the complete submission package.

The GitHub-hosted CI workflow was not triggered because this work was kept local.
The local checks above validate its backend components; they do not establish a
green hosted CI run. Use the README commands to reproduce the checks, including
`python tests/verify_recovery.py` against a disposable Compose project.
