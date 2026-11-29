# 002 - Keep Historian as a separate service

Status: proposed (the group should confirm before the final report).

## Context

Feedback on the first submission: if Historian only displays completed encounters
written by Encounter, keeping history inside Encounter would remove a distributed
write. A separate Historian is acceptable if the benefit is explained.

## Options

1. **History inside Encounter.** One database, one transaction: finishing an
   encounter and recording it cannot disagree. Fewer containers.
2. **Separate Historian** (current design). Encounter calls `POST /internal/history`
   when a run ends; Historian owns its own database and serves `GET /history`.

## Decision

Keep Historian separate, with these rules to keep the distributed write safe:

- **Encounter is the source of truth.** A run is durably marked `finished` in the
  Encounter database first (this is also what grants the reward, via Ownership).
- **The write to Historian is idempotent**, keyed by `run_id`. Encounter retries it
  until it succeeds; a repeated call changes nothing. So a crash between the two
  writes loses nothing: the history entry is created on the retry.
- **Read and write loads are different.** Encounter is write-heavy and
  state-machine shaped (live runs, timeouts); history is append-only and read by
  the player. Separate stores let each be shaped, secured and scaled on its own,
  and a Historian outage never blocks playing encounters.
- **Smaller blast radius**: the history database holds no live game state and no
  credentials.

## Consequences

- Cost: one more service, one more database and one extra service-to-service call
  to implement, test and secure.
- History can lag the encounter result by a retry. That is acceptable: `/history`
  is informational and nothing else reads it.
- If the group decides the cost is not worth it, the fallback is simple: move the
  `runs` table reading into Encounter and delete Historian from compose, gateway
  and the architecture diagram.
