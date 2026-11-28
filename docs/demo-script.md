# Atlas AI: 2–3 minute demo script

A shot list for a screen recording of the live site
(https://atlas-ai-lake-sigma.vercel.app). Times are targets; the whole video
should land between 2:30 and 3:00.

## Before you record

- **Gemini quota:** the live site's key must have quota left today (free tier:
  500 requests per model per day). Ask one question first to check.
- **Two browser windows**, 1440×900 or larger, zoom at 100%:
  1. **Owner window:** signed in as the owner of a workspace that has the
     sample policies uploaded (`sample-data/acme/*.md`), so the Evaluations page
     has a dataset and at least one run.
  2. **Visitor window:** private/incognito, signed out (for the landing page and
     the demo workspace).
- Dark theme in both. Close other tabs and notifications. Turn on "show
  clicks" in your recorder if it has one.
- Practise once: the answers are real, so wording can differ slightly from the
  lines below. That is fine.

## Shot list

| Time | Screen | What to do | What to say |
|---|---|---|---|
| 0:00–0:15 | Landing page (visitor) | Scroll slowly from the hero to the example answer card. | "This is Atlas AI, a multi-tenant RAG platform. Teams upload their policies and ask questions; every answer is cited, conflicting versions are resolved, and when the documents don't say, Atlas says so." |
| 0:15–0:30 | Landing page | Scroll through Use cases and Security, stop on the results row. | "It's built for company knowledge: HR, support, IT, finance. These numbers are from a real-model benchmark: zero citations of outdated policies, against 81 percent for a plain retrieval pipeline." |
| 0:30–0:40 | Demo workspace | Click **Explore the demo**. | "Visitors get a private, read-only demo workspace with sample policies." |
| 0:40–1:15 | Chat | Ask: *"A premium customer bought something 8 days ago. Can they still get a refund?"* Wait for the answer. Hover the citation chips, then point at the purple **Sources disagree** box. | "Three documents disagree: a 2024 refund policy, the current 2026 policy, and a premium exception. Atlas uses precedence rules: the 2024 policy is superseded, the old handbook is outdated, and the premium exception applies. So the answer is 10 days, and each sentence is cited." |
| 1:15–1:40 | Chat | Open **Why this answer?** and scroll through it. | "Why this answer shows the agent's work: how it searched, which versions it used and which it set aside, and that every claim was checked against its source. No document text is stored here, only decisions." |
| 1:40–1:55 | Chat | Ask: *"What is the stock option vesting schedule?"* | "When the documents don't contain the answer, Atlas doesn't guess. It says there isn't enough evidence." |
| 1:55–2:10 | Chat (owner window) | Switch windows. Click a source to show the preview, then 👎 on an answer and pick a reason. | "Users can open the exact cited passage, and rate answers. A thumbs down goes to the workspace admins." |
| 2:10–2:30 | Knowledge base (owner) | Open a document, show versions and the sharing panel (who can see it). | "Documents have versions with effective dates, and access control: restricted documents are only visible to the people they're shared with, and answers follow the same rules." |
| 2:30–2:50 | Evaluations (owner) | Show a dataset and a run with its scores. | "Admins can benchmark the assistant on their own documents, including questions that came from thumbs-down feedback." |
| 2:50–3:00 | Landing page or README | Show the logo and the GitHub repo. | "Every workspace is isolated in Postgres with row-level security. The code, tests and evaluation reports are on GitHub." |

## Short version (60 seconds)

Landing hero (5 s) → demo workspace → refund question with the conflict box
(25 s) → **Why this answer?** (15 s) → stock-option question abstains (10 s) →
logo and repo (5 s).

## After recording

- Trim waits while answers generate (keep about a second of the progress step
  so viewers see it is live).
- Add captions; many people watch without sound.
- Upload, then link it at the top of the README next to the live link.
