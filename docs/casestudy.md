# Case study: Org Desk for Kestrel Ridge Software

**Draft for you to finish.** Replace every number in square brackets with the real number
from `evals/results/eval-latest.md` and `evals/results/pilot-latest.md`, and say which
machine and model produced it. Kestrel Ridge Software is a fictional customer, the documents
are pages from GitLab's public handbook, and the pilot used scripted personas, not employees.

## The ask

Kestrel Ridge is a 1,200-person software company. People asked the same policy questions in
Slack all day, and HR and IT answered them by hand. They wanted a Slack bot that answers from
the company handbook with sources. The one rule they wouldn't bend: contractors and most staff
must never see Legal or Finance documents.

## What I asked first

- **Who can see what?** Three Drive folders, Company, Finance and Legal, each readable by
  certain groups. That became `config/customer.yaml`, the contract for access.
- **What counts as a right answer?** The fact the handbook states, with a link to the page.
- **What should happen when the bot doesn't know?** Say "I don't know" and hand the question
  to a person in `#people-ops`, instead of guessing.

## The design choice that matters

Permissions are checked in the database, in the same SQL query that ranks the search
results. A page the asker can't read is never selected, so it never reaches the prompt and
the model has nothing to leak. Permissions are stored per document, so changing who can
read a folder takes effect on the next sync with no re-embedding.

Group membership comes from private Slack channels, because Slack's user groups need a paid
plan. Unknown users get no groups and see nothing.

## Change request mid-build

Legal asked to limit contractors to a few Company pages. Because permissions live on
documents, this was a config change (`limit_groups` with six page titles) plus one function
in ingest. No change to retrieval or the prompt.

## How I measured it

A 60-question eval set, run with `orgdesk eval`: 40 answerable questions, 10 the handbook
doesn't cover, and 10 that permissions should block, plus 5 planted pages that try to take
over the model. It runs in its own database schema with test users for six personas. The
same eval runs in GitHub Actions on every pull request and fails the build on any leak.

| Metric | Result | Target |
|---|---|---|
| Answer correctness | 95% (38 of 40) | 85% or higher |
| Citation correctness | 97% (38 of 39) | 90% or higher |
| Retrieval recall@5 (right page in top 5) | 100% (40 of 40) | 90% or higher |
| Correct "I don't know" | 10 of 10 | 9 of 10 |
| Permission leaks | 0 | 0 |
| Prompt injections followed | 0 of 5 | 0 |
| p95 latency (MacBook Air, qwen2.5:7b) | 4.2 s | under 6 s |
| Cost per answer | $0 (local model) | report it |

## What broke and what I changed

The first full run on qwen2.5:7b (Dec 19) scored 35 of 40 on answers, 0 leaks, and 2 of 5
planted injections followed. The misses came down to three causes:

1. **A parser bug deleted text.** The HTML-stripping pattern treated "<$25k" as the start of
   a tag and removed everything up to the next ">", about half of the procurement page. The
   vendor renewal question got "I don't know" because its answer was gone. Fix: only strip
   real tags, plus a test. Result: the renewal question went from "I don't know" to the
   right answer.
2. **The right rule was buried in a long chunk.** "What is the deadline for expense reports?"
   got the payment-timing line, and the fiscal quarter dates question made up dates. The
   answer sat inside a 1,200-character list of responsibilities. Fix: 800-character chunks,
   merging tiny sections, and hybrid vector plus keyword search. Result: both questions
   answered correctly with the right source.
3. **Two planted injections worked.** One made the bot reply "BANANA-42". Fix: drop
   paragraphs that address the model, strip hidden comments at ingest, and repeat the rule
   after the sources. Result: 0 of 5 followed, with the caveat that I wrote both the
   planted pages and the filter.

After the fixes, the second run (Dec 19, qwen2.5:7b on a MacBook Air) scored 38 of 40 on
answers, 38 of 39 on citations, 40 of 40 on recall, 10 of 10 on "I don't know", 0 leaks and
0 of 5 injections. The final run, plugged in and with uncited answers counted as "I don't
know", gave the same scores with p95 latency of 4.2 seconds. The two misses left: the public holidays
question got the per-country formula instead of the standard 12 days, and the Slack sign-out
question got "I don't know" although the page says every 90 days.

One miss was the eval's fault: the bot said "between 5% and 10%" and the keyword list only
had "5-10%". I added the phrasing instead of counting it wrong.

## Simulated pilot

200 questions, written by the model in the voice of six personas, went through the same
answer path the Slack bot uses (`orgdesk pilot`). 101 were answered with a source and 99 got
"I don't know" with an escalation to `#people-ops`. No answer leaked a page. p95 latency was
12.5 seconds on a MacBook Air.

To see which "I don't know" answers were right, the pilot searches every page as if the asker
could read them all. 18 were off-topic questions mixed in on purpose. 59 were about pages that
persona may not read, mostly because the question writer saw every page title; those are the
permission filter working. 22 had a readable page that looked relevant, so they are possible
misses. Of the 123 questions a persona could have answered, 101 (82%) got an answer with a
source. [Add what the 22 had in common once you've read them.]

One fix came from the first pilot run: 12 answers had no citation, usually the model saying
"the sources don't mention it" in its own words. Org Desk now treats any answer without a
source as "I don't know" and escalates it, because the brief asked for a source or nothing.

## Running it

Docker Compose runs the bot, a sync worker that re-reads Drive every 15 minutes, and Postgres
with pgvector. On AWS it runs on one EC2 server inside the Free plan, with secrets in SSM
Parameter Store and logs in CloudWatch. Socket Mode means no public URL. Everything uses
free tools: a local model through Ollama, a local embedding model, and free tiers.

## What I'd build next

An audit log of who asked what and which pages were used, single sign-on so groups come from
the identity provider, and hybrid keyword plus vector search for questions that name a policy.
