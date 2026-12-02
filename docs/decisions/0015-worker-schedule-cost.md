# 0015. Worker schedule and memory sized for the free tier

- Status: Accepted
- Date: 2026-12-02

## Context
ADR 0010 started the `atlas-worker` Cloud Run job every minute (about 43,000
executions a month). Even when the queue is empty, each execution pays for a
container start, Python imports, and database and Qdrant connections on
1 vCPU and 2 GiB. In November this used up the monthly Cloud Run free tier,
and "Jobs CPU" became the project's main charge while the app was mostly idle.

## Decision
- Default schedule is every 10 minutes (`*/10 * * * *`), set by
  `WORKER_SCHEDULE` in `infrastructure/gcp/setup.sh`.
- Default worker memory is 1 GiB. The GitHub variable `WORKER_MEMORY`
  overrides it. The worker calls remote embedding APIs and loads no local
  models.

## Consequences
- Idle executions drop about tenfold, which should keep idle cost within the
  free tier (a target, not a measured result).
- Documents can wait up to about 10 minutes before ingestion starts. An
  upload-triggered execution of the job from the API would remove both the
  delay and the idle runs; it is a possible follow-up.
- If a large document runs out of memory, set `WORKER_MEMORY=2Gi`.
- An existing deployment changes only when `setup.sh` is rerun or the
  Scheduler job is updated by hand.
