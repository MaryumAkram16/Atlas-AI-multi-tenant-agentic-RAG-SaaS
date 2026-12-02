# Deployment runbook

Target: API and worker on Google Cloud Run, frontend on Vercel, database/auth/
storage on a dedicated Supabase project, vectors on Qdrant Cloud
([ADR 0010](decisions/0010-deployment.md)). Steps 1–4 are one-time.

## 1. Supabase project

> Done for this deployment: project `atlas-ai` (ref `gfgnhrgasxqgijmcnivp`,
> region `ap-northeast-1`) exists, the private `documents` bucket is created, and
> Vercel has `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY`. Remaining: reset and
> note the database password, set the Auth Site URL, copy the service_role key
> and legacy JWT secret for step 3. Use a matching GCP region (`asia-northeast1`).

1. Create a project named `atlas-ai` (not one shared with another app). Note the
   **project ref**, the **database password**, and from **Connect** the
   **transaction pooler host** (e.g. `aws-0-eu-west-1.pooler.supabase.com`).
2. Storage → create a **private** bucket named `documents`.
3. Auth → URL configuration: set **Site URL** to the Vercel URL and add it to
   the redirect allow list. Keep email confirmation on.
4. Project settings → API: copy the **anon** key (browser) and the
   **service_role** key (server-side Storage only).

## 2. Qdrant Cloud

Create a free cluster; note its URL and API key.

## 3. Google Cloud (Cloud Shell)

```bash
git clone https://github.com/MaryumAkram16/Atlas-AI-multi-tenant-agentic-RAG-SaaS && cd Atlas-AI-multi-tenant-agentic-RAG-SaaS
```

```bash
PROJECT_ID=<gcp-project> REGION=europe-west1 SUPABASE_REF=<ref> SUPABASE_POOLER_HOST=<pooler-host> BILLING_ACCOUNT=<billing-account-id> bash infrastructure/gcp/setup.sh
```

The script prompts for the Supabase database password, OpenAI key, Qdrant key,
Supabase service_role key and legacy JWT secret (tokens signed with the
project's asymmetric keys are verified via JWKS; HS256 ones with the secret), stores them in Secret Manager (never printed),
generates the `atlas_api`/`atlas_worker` database passwords, sets up keyless
GitHub deploys, the worker schedule and a budget alert, and prints the GitHub
variables to add.

## 4. GitHub `production` environment

Settings → Environments → `production` → Variables:

| Variable | Example |
|---|---|
| `GCP_PROJECT_ID`, `GCP_REGION`, `GCP_WIF_PROVIDER`, `GCP_DEPLOY_SA` | printed by `setup.sh` |
| `SUPABASE_URL` | `https://<ref>.supabase.co` |
| `QDRANT_URL` | `https://<cluster>.cloud.qdrant.io:6333` |
| `CORS_ALLOWED_ORIGINS` | `https://atlas-ai-lake-sigma.vercel.app` |
| `LLM_MODEL` (optional) | `gpt-4o-mini` |
| `LLM_INPUT_PRICE_PER_1M`, `LLM_OUTPUT_PRICE_PER_1M` (optional) | from your provider's price list |
| `API_MAX_INSTANCES` (optional) | `3` |
| `WORKER_MEMORY` (optional) | `1Gi` (raise to `2Gi` if large documents fail with out-of-memory) |
| `OPENAI_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` (optional) | another OpenAI-compatible provider; see below |

**Using Google Gemini instead of OpenAI.** Gemini offers an OpenAI-compatible
API. Paste the Gemini API key where `setup.sh` asks for the OpenAI key (it is
stored as `OPENAI_API_KEY`), and set:

| Variable | Value |
|---|---|
| `OPENAI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` (used in production since 2026-11-27: about 1 s per call on the free tier, where `gemini-3.8-flash` took over 2 minutes and timed out) |
| `LLM_REASONING_EFFORT` | leave unset for Flash-Lite; `low` only for the larger "thinking" Flash models |
| `LLM_MAX_TOKENS` | `2048` (thinking tokens can count toward the limit) |
| `AGENT_REASONER` | `heuristic` (planning and evidence checks without the model: one model call per answer instead of 4-7) |
| `AGENT_WEAK_EVIDENCE` | `answer` (with weak evidence after rewrites, let the model decide; measured: false abstentions 8.5% to 3.2%, correct abstentions still 100%) |
| `AGENT_TIMEOUT_SECONDS` | `120` (thinking models are slower; Cloud Run allows up to 300) |
| `EMBEDDING_MODEL` | `gemini-embedding-001` (verified to return 1536 dimensions) |
| `EMBEDDING_DIMENSIONS` | `1536` (keep it fixed: the Qdrant collection is created with this size) |

Thinking tokens are counted as output tokens in usage and cost.

Choose the embedding model before uploading documents; switching later means
reindexing everything.

Optionally require a reviewer on the environment so deploys need approval.

## 5. Deploy

Merge to `main`. CI runs; when it passes, **Deploy** builds the image, runs
migrations (`atlas-migrate`), deploys `atlas-api` and `atlas-worker`, and checks
`/ready`. The API URL is in the run summary. Manual run: Actions → Deploy → Run.

## 6. Frontend (Vercel)

Project `atlas-ai` → Settings → Environment Variables (Production):
`VITE_SUPABASE_URL=https://<ref>.supabase.co`, `VITE_SUPABASE_ANON_KEY=<anon key>`,
`VITE_API_URL=<Cloud Run API URL>`, then redeploy. Set the production branch to
`main`.

## 7. Verify

```bash
ATLAS_API_URL=<api-url> SUPABASE_URL=https://<ref>.supabase.co SUPABASE_ANON_KEY=<anon> DEMO_ACME_EMAIL=<you+acme@...> DEMO_NOVA_EMAIL=<you+nova@...> DEMO_PASSWORD=<pw> python scripts/demo.py
```

(Confirm both demo emails first; Supabase sends confirmation links.)

## 8. Public demo workspace (optional)

Lets visitors try Atlas without an account. Each visitor gets a private
anonymous session and joins one sample workspace as a **viewer** (ask questions,
open sources, give feedback; no uploads, no workspace creation, no member list).

1. Sign in to the app with an account you control (not a personal email: it is
   the demo workspace's owner) and create a workspace such as "Atlas demo".
   Upload `sample-data/acme/*.md` and wait until every document is ready.
2. Supabase → Authentication → Sign In / Providers → enable **anonymous
   sign-ins**. Turn on CAPTCHA protection (Authentication → Attack Protection)
   to slow down automated sign-ups.
3. Tell the database which workspace is the demo (run once; the API cannot change it):

   ```bash
   gcloud run jobs execute atlas-migrate --region <region> --wait \
     --args="-m,app.db.manage,demo-config,<organization-id>"
   ```

   `--args="-m,app.db.manage,demo-config,--clear"` turns it off again.
4. Vercel: add `VITE_DEMO_ENABLED=true` and redeploy. The sign-in page shows
   "Explore the demo without an account".

Limits: visitors share the workspace's daily question quota (`QUOTA_FREE_*`
for a free-plan workspace) and the per-user rate limit. Anonymous users pile up
in Supabase Auth; delete old ones periodically (Supabase documents a SQL
snippet for anonymous users older than 30 days). Feedback from visitors is
visible to the demo workspace's owner and admins.

## Before going public

- Budget alert created (step 3), Cloud Run max instances capped, OpenAI usage
  limit set in the OpenAI dashboard, app quotas reviewed (`QUOTA_*`).
- Rollback: Cloud Run → `atlas-api` → Revisions → route traffic to the previous
  revision. Migrations are forward-only in production; test downgrades locally.
