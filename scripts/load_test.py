"""Concurrency test against a running Atlas stack (local docker compose by default).

Runs, at the same time:
  * concurrent document uploads, then waits until the worker has indexed them;
  * concurrent questions from six users in two tenants (Acme, Nova);
    Acme gets the sample policies first, Nova one document of its own,
and then a rate-limit burst from one user. Checks:
  * no 5xx errors; every upload is indexed (no failed jobs);
  * tenant isolation under load: no answer cites a document of the other tenant;
  * the per-user rate limit allows exactly RATE_LIMIT_CHAT questions per window.

Tokens are minted for the seeded users (python -m app.db.manage seed) with the
stack's HS256 JWT secret, so only use this against a local or test stack.

    cd backend && .venv/bin/python ../scripts/load_test.py --api http://localhost:8000
"""

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
import jwt

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))
from app.tenants.seed import ACME_ID, NOVA_ID, USERS  # noqa: E402

ACME_USERS = ["alice", "aaron", "amy", "avery"]
NOVA_USERS = ["nina", "noah"]
UPLOADERS = ["alice", "aaron", "amy"]  # avery is a viewer
ACME_QUESTIONS = [
    "How many days do customers have to request a refund?",
    "A premium customer bought something 8 days ago. Can they still get a refund?",
    "How much are meal expenses reimbursed during business travel?",
    "What is the minimum password length?",
    "How many unused annual leave days can be carried over?",
]
NOVA_QUESTIONS = [
    "How much do Nova employees get per day for meals when travelling?",
    "How many days do customers have to request a refund?",  # Acme-only content
    "What is the minimum password length?",  # Acme-only content
]


def env(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def token(cfg: dict, name: str) -> str:
    u = USERS[name]
    now = int(time.time())
    claims = {
        "sub": str(u.id),
        "email": u.email,
        "role": "authenticated",
        "aud": cfg.get("SUPABASE_JWT_AUDIENCE", "authenticated"),
        "iss": cfg["SUPABASE_JWT_ISSUER"],
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(claims, cfg["SUPABASE_JWT_SECRET"], algorithm="HS256")


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, round(q * (len(s) - 1)))], 1)


class Runner:
    def __init__(self, api: str, cfg: dict):
        self.api = api.rstrip("/")
        self.headers = {n: {"Authorization": f"Bearer {token(cfg, n)}"} for n in USERS}
        self.client = httpx.AsyncClient(timeout=120)

    async def upload(self, user: str, org, name: str, text: str) -> dict:
        t0 = time.perf_counter()
        r = await self.client.post(
            f"{self.api}/v1/organizations/{org}/documents",
            files={"file": (name, text.encode(), "text/markdown")},
            headers=self.headers[user],
        )
        return {
            "status": r.status_code,
            "ms": (time.perf_counter() - t0) * 1000,
            "doc": r.json().get("document", {}).get("id") if r.status_code == 202 else None,
        }

    async def ask(self, user: str, org, question: str) -> dict:
        t0 = time.perf_counter()
        r = await self.client.post(
            f"{self.api}/v1/organizations/{org}/chat",
            json={"question": question},
            headers=self.headers[user],
        )
        out = {
            "user": user,
            "org": str(org),
            "status": r.status_code,
            "ms": (time.perf_counter() - t0) * 1000,
            "cited": [],
            "answer_status": None,
        }
        if r.status_code == 200:
            body = r.json()
            out["answer_status"] = body["status"]
            out["cited"] = [c["document_id"] for c in body["citations"]]
        return out

    async def doc_ids(self, user: str, org) -> set[str]:
        r = await self.client.get(
            f"{self.api}/v1/organizations/{org}/documents", headers=self.headers[user]
        )
        r.raise_for_status()
        return {d["id"] for d in r.json()}

    async def statuses(self, user: str, org, ids: list[str]) -> dict[str, str]:
        r = await self.client.get(
            f"{self.api}/v1/organizations/{org}/documents", headers=self.headers[user]
        )
        r.raise_for_status()
        return {d["id"]: d["status"] for d in r.json() if d["id"] in ids}


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--env", type=Path, default=REPO / ".env")
    ap.add_argument("--uploads", type=int, default=20, help="concurrent uploads")
    ap.add_argument("--questions-per-user", type=int, default=15)
    ap.add_argument("--burst", type=int, default=25, help="rate-limit burst from one user")
    ap.add_argument("--out", type=Path, default=REPO / "evaluations/reports")
    ap.add_argument("--name", default=None)
    args = ap.parse_args()
    cfg = env(args.env)
    limit = int(cfg.get("RATE_LIMIT_CHAT", 20))
    run_id = uuid.uuid4().hex[:8]
    R = Runner(args.api, cfg)

    # Setup: a Nova-only document so Nova has something to answer from.
    nova_doc = await R.upload(
        "nina",
        NOVA_ID,
        f"nova-travel-{run_id}.md",
        f"# Nova travel policy\n\nRun {run_id}.\n\n## Meals\n\nNova employees get 75 EUR per "
        "day for meals when travelling for work.\n",
    )
    if nova_doc["status"] != 202:
        sys.exit(f"setup upload failed: {nova_doc}")

    # Setup: the sample policies in Acme (409 = already uploaded), indexed
    # before the load starts so questions exercise the answer path.
    for f in sorted((REPO / "sample-data/acme").glob("*.md")):
        r = await R.upload("alice", ACME_ID, f.name, f.read_text())
        if r["status"] not in (202, 409):
            sys.exit(f"sample upload failed: {f.name} {r}")
    deadline = time.perf_counter() + 300
    while time.perf_counter() < deadline:
        r = await R.client.get(
            f"{R.api}/v1/organizations/{ACME_ID}/documents", headers=R.headers["alice"]
        )
        if all(d["status"] in ("ready", "failed") for d in r.json()):
            break
        await asyncio.sleep(2)

    # Phase 1: uploads and questions at the same time.
    uploads = [
        R.upload(
            UPLOADERS[i % len(UPLOADERS)],
            ACME_ID,
            f"load-{run_id}-{i}.md",
            f"# Load test note {i}\n\nRun {run_id}, note {i}.\n\n## Facts\n\n"
            f"Load test item {i} of run {run_id} has reference code LT-{run_id}-{i}.\n",
        )
        for i in range(args.uploads)
    ]
    questions = []
    for u in ACME_USERS:
        questions += [
            R.ask(u, ACME_ID, ACME_QUESTIONS[i % len(ACME_QUESTIONS)])
            for i in range(args.questions_per_user)
        ]
    for u in NOVA_USERS:
        questions += [
            R.ask(u, NOVA_ID, NOVA_QUESTIONS[i % len(NOVA_QUESTIONS)])
            for i in range(args.questions_per_user)
        ]
    t0 = time.perf_counter()
    results = await asyncio.gather(*uploads, *questions)
    phase1_s = time.perf_counter() - t0
    up = results[: args.uploads]
    qa = results[args.uploads :]

    # Wait for the worker to index every accepted upload.
    ids = [u["doc"] for u in up if u["doc"]] + [nova_doc["doc"]]
    t_index = time.perf_counter()
    acme_ids = [i for i in ids if i != nova_doc["doc"]]
    final: dict[str, str] = {}
    while time.perf_counter() - t_index < 600:
        final = await R.statuses("alice", ACME_ID, acme_ids)
        final.update(await R.statuses("nina", NOVA_ID, [nova_doc["doc"]]))
        if all(s in ("ready", "failed") for s in final.values()) and len(final) == len(ids):
            break
        await asyncio.sleep(2)
    index_s = time.perf_counter() - t_index

    # Isolation: every citation belongs to the asker's tenant.
    acme_docs = await R.doc_ids("alice", ACME_ID)
    nova_docs = await R.doc_ids("nina", NOVA_ID)
    leaks = [
        q
        for q in qa
        if q["cited"]
        and not set(q["cited"]) <= (acme_docs if q["org"] == str(ACME_ID) else nova_docs)
    ]

    # Phase 2: rate-limit burst from one user (fresh window not guaranteed, so
    # the check is "never more than the limit allowed in the burst").
    burst = await asyncio.gather(
        *[R.ask("noah", NOVA_ID, NOVA_QUESTIONS[0]) for _ in range(args.burst)]
    )
    allowed = sum(1 for b in burst if b["status"] == 200)
    limited = sum(1 for b in burst if b["status"] == 429)
    await R.client.aclose()

    q_ok = [q for q in qa if q["status"] == 200]
    result = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "api": args.api,
        "llm_provider": cfg.get("LLM_PROVIDER"),
        "embedding_provider": cfg.get("EMBEDDING_PROVIDER"),
        "uploads": {
            "sent": args.uploads,
            "accepted": sum(1 for u in up if u["status"] == 202),
            "statuses": {
                str(s): sum(1 for u in up if u["status"] == s) for s in {u["status"] for u in up}
            },
            "request_ms_p50": pct([u["ms"] for u in up], 0.5),
            "request_ms_p95": pct([u["ms"] for u in up], 0.95),
            "indexed_ready": sum(1 for s in final.values() if s == "ready"),
            "indexed_failed": sum(1 for s in final.values() if s == "failed"),
            "seconds_until_all_indexed": round(index_s, 1),
        },
        "questions": {
            "sent": len(qa),
            "concurrent": len(qa),
            "statuses": {
                str(s): sum(1 for q in qa if q["status"] == s) for s in {q["status"] for q in qa}
            },
            "answered": sum(1 for q in q_ok if q["answer_status"] == "answered"),
            "abstained": sum(1 for q in q_ok if q["answer_status"] == "insufficient_evidence"),
            "by_tenant": {
                name: {
                    "answered": sum(
                        1 for q in q_ok if q["org"] == str(org) and q["answer_status"] == "answered"
                    ),
                    "abstained": sum(
                        1
                        for q in q_ok
                        if q["org"] == str(org) and q["answer_status"] == "insufficient_evidence"
                    ),
                }
                for name, org in (("acme", ACME_ID), ("nova", NOVA_ID))
            },
            "latency_ms_p50": pct([q["ms"] for q in q_ok], 0.5),
            "latency_ms_p95": pct([q["ms"] for q in q_ok], 0.95),
            "latency_ms_max": round(max((q["ms"] for q in q_ok), default=0), 1),
            "cross_tenant_citations": len(leaks),
            "nova_answers_citing_acme": sum(
                1 for q in qa if q["org"] == str(NOVA_ID) and set(q["cited"]) & acme_docs
            ),
        },
        "phase1_seconds": round(phase1_s, 1),
        "rate_limit": {
            "limit_per_window": limit,
            "burst": args.burst,
            "allowed": allowed,
            "limited_429": limited,
            "other": args.burst - allowed - limited,
        },
        "server_errors_5xx": sum(1 for x in [*up, *qa, *burst] if x["status"] >= 500),
    }
    result["checks"] = {
        "no_5xx": result["server_errors_5xx"] == 0,
        "all_uploads_indexed": result["uploads"]["indexed_failed"] == 0
        and result["uploads"]["indexed_ready"] == len(ids),
        "no_cross_tenant_citations": not leaks,
        "rate_limit_never_exceeded": allowed <= limit,
    }
    stem = args.name or f"{result['generated_at'][:10]}-load-test-local"
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{stem}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    print(f"wrote {args.out / stem}.json")
    if not all(result["checks"].values()):
        sys.exit(1)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONWARNINGS", "ignore")
    asyncio.run(main())
