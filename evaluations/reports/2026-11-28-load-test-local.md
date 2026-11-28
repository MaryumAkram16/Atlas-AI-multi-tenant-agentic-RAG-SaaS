# Concurrency test: local stack (2026-11-28)

Script: [`scripts/load_test.py`](../../scripts/load_test.py) · raw results:
[`2026-11-28-load-test-local.json`](2026-11-28-load-test-local.json)

## Setup

- **Machine:** the local Docker Compose stack on one 4-CPU, 15 GB machine. One
  API container (a single uvicorn process), one worker, Postgres, Qdrant.
- **Models:** offline. `LLM_PROVIDER=extractive`, `EMBEDDING_PROVIDER=hash`. So
  this measures the platform (auth, RLS, retrieval, the agent graph, the queue),
  not model latency. With a hosted model, each answer also waits for the model.
- **Data:**
  - Acme has the 19 sample policies.
  - Nova has one document of its own.
- **Limits:** `RATE_LIMIT_CHAT=20` questions per user per 60 s.

## What runs

1. **Load phase**, everything started at the same moment:
   - 20 Markdown uploads into Acme by three members;
   - 90 questions: 15 from each of four Acme users (the owner, an admin, a
     member and a viewer) and two Nova users.
   - Nova asks one question its own document answers and two that only Acme's
     documents answer. These must be declined: they test isolation.
2. **Indexing:** wait until every upload is `ready` or `failed`.
3. **Isolation check:** every citation must belong to the asker's own workspace.
4. **Rate-limit burst:** 25 simultaneous questions from one Nova user, who has
   already used 15 of the 20 allowed this minute.

## Results

| Check | Result |
|---|---|
| Server errors (5xx), all requests | **0** |
| Uploads accepted / indexed / failed | 20 / 20 (+1 setup) / 0 |
| Questions returning 200 | 90 / 90 |
| Answers citing another workspace's document | **0** |
| Nova answers citing an Acme document | **0** |
| Rate-limit burst: allowed / 429 | 5 / 20 (exactly the 5 left of 20) |

**Answers:**

| Workspace | Answered | Declined | Expected |
|---|---|---|---|
| Acme | 48 | 12 | All 12 are the password-length question. The offline extractive model also declines it when asked alone, so this is the model's behaviour, not the load. |
| Nova | 10 | 20 | Correct: 10 answered from Nova's own document; the 20 questions about Acme-only content were all declined. |

**Latency** (90 questions in flight at once):

| | ms |
|---|---|
| Question, p50 | 3,349 |
| Question, p95 | 3,736 |
| Question, max | 3,741 |
| The same questions one at a time, p50 (10 runs) | 129 |
| Upload request, p50 / p95 | 516 / 610 |
| Whole load phase (90 questions + 20 uploads) | 3.8 s |

All uploads were indexed by the time the load phase finished. The worker kept
up, so the wait after it was 0 s.

## What this shows

- **Isolation holds under concurrency.** With six users in two workspaces hitting
  the API at once, no answer cited a document from the other workspace, and Nova
  declined every question only Acme's documents could answer.
- **No errors and no lost jobs.** Every request succeeded or was deliberately
  rate-limited. The Postgres-backed queue indexed every upload exactly once
  while the questions ran.
- **The rate limiter is exact under a burst.** With 5 requests left, a burst of
  25 let exactly 5 through.
- **Throughput is the limit, not correctness.** The API runs as one process, so
  90 simultaneous questions queue: each took about 3.3 s instead of about
  0.13 s, which is roughly 24 questions per second on this machine. To serve more
  at once, add uvicorn workers or Cloud Run instances (the API is stateless).
  Those settings were not tested here.

## Caveats

- One local machine, one run, offline models; numbers will differ in production.
- The hosted deployment was not load-tested. Its free-tier Gemini quota (500
  requests per model per day) would be used up, and its latency is dominated by
  the model.
- 90 concurrent questions is a modest load. This is a correctness-under-
  concurrency test, not a capacity benchmark.

## Re-run

```bash
docker compose up -d
cd backend && .venv/bin/python ../scripts/load_test.py
```

Use the seeded local stack only: the script signs tokens with the stack's JWT
secret. Wait a minute between runs so the per-user rate-limit window resets.
