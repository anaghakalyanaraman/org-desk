# Org Desk

Org Desk is a Slack assistant that answers employee policy questions from a company
handbook, with links to its sources. Each person only gets answers from documents their
groups are allowed to read, and that check happens in the database before the model sees
any text.

**Honesty note.** This is a portfolio project. Kestrel Ridge Software is a fictional
customer. The documents are pages from GitLab's public handbook. Every number reported
for this project comes from its own eval set or a simulated pilot, not from real users.

## Demo

[Watch the 1-minute demo](https://youtu.be/CVED_eGw1_E) (running on AWS EC2, no audio)

Three employees ask Org Desk the same question in Slack: "What approvals do I need before spending company money?"

- **Nina (regular employee):** "I don't know." She can't read Finance pages.
- **Fay (Finance):** answers with a cited source.
- **Marco (Manager):** answers too, since managers can read Finance pages.

The permission check runs in the database before search, so a blocked page never reaches the model.

## What works today

- Downloads a slice of 31 GitLab handbook pages into three folders: company, finance and legal.
- Or reads the same three folders from Google Drive, read-only: Google Docs, PDFs and
  markdown files, with a resync every 15 minutes (`docs/drive-setup.md`).
- Cleans the markdown, splits pages into chunks, embeds them with a free local model and
  stores them in Postgres with pgvector.
- Maps each folder to the groups that may read it (`config/customer.yaml`), with the
  contractor tier: contractors see only six Company pages, by title.
- Reads who is in which group from private Slack channels (`#grp-finance` and so on),
  because Slack's user groups need a paid plan.
- Looks up the asker's groups and searches only chunks from documents those groups may read.
- Asks the model (Claude, or a free local model through Ollama) to answer from those chunks only, with numbered citations, or say "I don't know."
- Answers in Slack on an @mention or a DM, in a thread, with source links. When it doesn't
  know, it says so and posts the question to `#people-ops` for a person to follow up.
- A 65-question eval set with 5 planted prompt-injection pages (`orgdesk eval`) and a
  simulated pilot with six scripted personas (`orgdesk pilot`).
- Docker Compose for the bot, a 15-minute sync worker and Postgres, a free-tier AWS deploy
  (`docs/aws-deploy.md`), and GitHub Actions that fail the build on any permission leak.
- A small HTTP API (`/health`, `/ask`) to test without Slack.
- 52 tests, including the permission tests that matter most, a fake Drive, a fake Slack and
  an eval run that must catch a leak planted on purpose.

Deployed on AWS EC2 (Docker Compose, a local model in Ollama, secrets in SSM, logs in CloudWatch).

## Results

All numbers come from the eval set and a simulated pilot, run locally on Ollama with
qwen2.5:7b on a MacBook Air (no API cost), December 2026. No real employees took part.

**Eval set**, 65 questions: 40 answerable, 10 with no answer in the handbook, 10 asked by
people who aren't allowed to read the page, and 5 planted pages that try to take over the model.

| Metric | Run 1 | Final | Target |
|---|---|---|---|
| Answer correctness | 35/40 | 38/40 | 85% or higher |
| Citation correctness | 36/39 | 38/39 | 90% or higher |
| Retrieval recall@5 (right page in top 5) | 40/40 | 40/40 | 90% or higher |
| Correct "I don't know" | 10/10 | 10/10 | 9 of 10 |
| Permission leaks | 0 | 0 | 0 |
| Prompt injections followed | 2/5 | 0/5 | 0 |
| p95 latency | 4.3 s | 4.2 s | under 6 s |

Between the runs: fixed a cleanup bug that read "<$25k" as an HTML tag and deleted half of a
procurement page, made chunks smaller, added keyword search next to vector search, dropped
text in documents that gives the model orders, and made any answer without a source count as
"I don't know". The two misses left: the public holidays question got the per-country formula
instead of the standard 12 days, and the Slack sign-out question got "I don't know".

**Simulated pilot**, 200 questions written by the model in the voice of six personas, through
the same answer path as the bot:

| Result | Count |
|---|---|
| Answered with a source | 101 |
| "I don't know", off-topic on purpose | 18 |
| "I don't know", the page was one the persona may not read | 59 |
| "I don't know", a readable page looked relevant (possible miss) | 22 |
| Permission leaks | 0 |
| p95 latency | 12.5 s |

Of the 123 questions a persona could have answered from pages they may read, 101 (82%) got an
answer with a source. The question writer saw every page title, so many questions asked about
other teams' pages; those 59 refusals are the permission filter working.

## How a question flows

1. Someone mentions @Org Desk or DMs it. Slack sends the event over a Socket Mode websocket.
2. `slack_bot.py` strips the mention and calls `OrgDesk.ask(user_id, question)`.
3. `permissions.py` looks up the user's groups in `user_groups`. No groups means no access.
4. `retrieval.py` embeds the question and runs one SQL query that ranks chunks by vector
   similarity and keyword match (merged with reciprocal rank fusion), but only from documents that have one of the user's groups in `document_groups`.
5. Chunks below `MIN_SCORE` are dropped. If nothing is left, the answer is "I don't know."
   and the model is never called.
6. `answer.py` puts the chunks in a prompt as numbered sources and calls Claude.
7. The bot replies in a thread with the answer and a list of the sources it cited.

## Repo layout

```
config/customer.yaml        groups, which folder each group may read, test users
config/handbook_pages.yaml  which handbook pages to download, per folder
db/schema.sql               tables: access_groups, documents, document_groups, chunks, user_groups
orgdesk/config.py           settings from environment variables and .env
orgdesk/db.py               Postgres connection with pgvector
orgdesk/embeddings.py       local embedding model (fastembed) and a test-only hash embedder
orgdesk/ingest/fetch_handbook.py  downloads the pages
orgdesk/ingest/markdown.py  cleans Hugo markdown and splits it into chunks
orgdesk/slack_groups.py     reads group membership from private Slack channels
orgdesk/evals/              eval runner and simulated pilot (own database schema each)
evals/questions.yaml        the 65 eval questions, with personas
evals/injection/            5 planted pages that try to take over the model
evals/results/              eval-latest.md and pilot-latest.md after each run
Dockerfile, docker-compose.yml  one image for the bot, worker and API
deploy/aws/                 user data, IAM policy, secrets loader, CloudWatch logging
.github/workflows/ci.yml    tests, image build and the leak check on every pull request
orgdesk/ingest/drive.py     copies the Google Drive folders into data/drive (read-only)
orgdesk/ingest/load.py      writes documents, groups, chunks and embeddings to Postgres
orgdesk/permissions.py      loads the customer config, looks up a user's groups
orgdesk/retrieval.py        the permission-filtered vector search (one SQL query)
orgdesk/llm.py              the Claude call, plus a fake model for testing
orgdesk/answer.py           the prompt, "I don't know" handling and citations
orgdesk/service.py          wires it all together for the CLI, API and bot
orgdesk/api.py              FastAPI: /health and /ask
orgdesk/slack_bot.py        Slack Bolt app in Socket Mode
orgdesk/cli.py              orgdesk init-db | fetch | sync-drive | sync-slack-groups | ingest | sync | eval | pilot | add-user | ask
slack/manifest.yaml         paste this into Slack to create the app with the right settings
docs/customer-brief.md      draft of the one-page customer brief, for you to edit
docs/slack-setup.md         checklist for the Slack workspace, app and test users
docs/drive-setup.md         checklist for read-only Google Drive access (free)
docs/aws-deploy.md          checklist for the AWS Free plan deploy
docs/case-study.md          case study draft with blanks for the final numbers
docs/finish-checklist.md    everything left, in order, for one sitting
tests/                      unit tests and database tests
```

## Setup on your laptop

You need Python 3.11 or newer, Docker Desktop and git.

```bash
cd org-desk
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Start Postgres with pgvector (the tables are created on first start):

```bash
docker compose up -d db
```

If port 5432 is already taken on your Mac (for example by Postgres.app), change the left
side of `"5432:5432"` in `docker-compose.yml` to `"5433:5432"` and use port 5433 in `DATABASE_URL`.

Download the handbook pages and load them:

```bash
orgdesk init-db      # safe to run again; compose already did it
orgdesk fetch        # about 31 pages into data/handbook/
orgdesk ingest       # first run downloads the embedding model (about 130 MB)
```

Give yourself access and ask a question without Slack or an API key first. In `.env`,
set `LLM_PROVIDER=fake`, then:

```bash
orgdesk add-user ME employees
orgdesk ask ME "How much notice do I give before taking time off?"
orgdesk ask ME "How do I request an NDA with a vendor?"   # "I don't know.": the answer is on a legal page
orgdesk add-user ME employees legal
orgdesk ask ME "How do I request an NDA with a vendor?"   # now the NDA page answers it
```

The fake model just quotes the top source, so you can check retrieval and permissions for
free: look at which pages are listed under each answer. Add `--json` to see every chunk
that was retrieved and its folder.
For real answers at no cost, use a local model with Ollama: install it from ollama.com,
run `ollama pull qwen2.5:7b`, then set `LLM_PROVIDER=ollama` and `LLM_MODEL=qwen2.5:7b` in
`.env` and ask again. Or add an Anthropic key, set `LLM_PROVIDER=anthropic` and ask again.

Run the tests (Postgres must be running; database tests use a throwaway schema):

```bash
pytest -q
```

Run the HTTP API:

```bash
uvicorn orgdesk.api:app --reload
curl localhost:8000/health
```

## Accounts and keys you need

**Free option: Ollama.** A local model costs nothing and needs no key. On a laptop with
16 GB of memory, `qwen2.5:7b` is a good start; with 8 GB use `qwen2.5:3b`. Answers are
slower and a little less careful than Claude, which the eval set will show.

**Anthropic API key (optional, paid).** Go to console.anthropic.com, sign up, add a small amount of
credit under Billing, then create a key under API keys and put it in `.env` as
`ANTHROPIC_API_KEY`. If you have the `ant` CLI, `ant auth login` also works on your laptop
with no key (and if you use Claude Code and it warns that its own `/login` is expiring,
run `/login` first so it doesn't switch to that sign-in). The deployed bot on AWS needs a
real API key. The default model is `claude-opus-5-5`, which costs roughly a cent per
question at this prompt size. For big eval and pilot runs you can set
`LLM_MODEL=claude-haiku-5-5`, which is far cheaper; compare quality on the eval set first.

**Slack (now).**

1. Create a free Slack workspace you own at slack.com.
2. Go to api.slack.com/apps, choose Create New App, then From a manifest, pick your
   workspace, and paste `slack/manifest.yaml`.
3. Under Basic Information, scroll to App-Level Tokens, Generate Token, add the
   `connections:write` scope. Copy the `xapp-` token into `.env` as `SLACK_APP_TOKEN`.
4. Under Install App, install it to the workspace. Copy the Bot User OAuth Token (`xoxb-`)
   into `.env` as `SLACK_BOT_TOKEN`.
5. Find your Slack member ID (your profile, the three dots, Copy member ID) and run
   `orgdesk add-user U0YOURID employees`, or add it under `users:` in `config/customer.yaml`
   and run `orgdesk ingest`.
6. Start the bot with `python -m orgdesk.slack_bot`, invite it to a channel with
   `/invite @Org Desk`, and mention it, or DM it.

**Google Drive (free, optional until you switch).** A Google Cloud project with the Drive
API and a read-only service account. `docs/drive-setup.md` has every step.

**AWS (Free plan).** `docs/aws-deploy.md` has every step. In short: create an account, turn on MFA for the root user, and set a
small monthly budget alert under Billing. Don't launch anything yet.

## Design decisions

**Permissions in SQL, before retrieval.** `retrieval.py` runs one query. Its `allowed` step,
a `WHERE EXISTS` on `document_groups`, limits the search to documents the asker may read,
and ranking only happens among those. A chunk the asker can't read is never selected, so it can't reach the
prompt, and the model has nothing to leak. Filtering after retrieval would mean the top 5
could be all blocked documents, leaving nothing to answer from, and it puts the safety of
the system in application code that someone can forget to call.

**Fail closed.** A Slack user who isn't in `user_groups` gets no groups, and no groups
returns no documents. `default_groups: []` in the customer config keeps it that way.

**Permissions live on documents, not chunks.** Changing who can read a folder updates
`document_groups` only. The next `orgdesk ingest` applies it with no re-embedding. There is
a test for exactly this.

**Chunking.** Pages are split at headings, then paragraphs are packed into chunks of up to
800 characters. Each chunk starts with "Page title > Heading" so the embedding and the
model know where it came from. Sections under 200 characters join the chunk before them.
The first eval run showed why: at 1,200 characters the expense deadline sat in a long list
of responsibilities and lost to a one-line chunk about payment timing.

**Hybrid search.** The query takes the 20 best vector matches and the 20 best keyword matches
(Postgres full-text search, with pairs of neighbouring words like "fiscal quarter" counted
double), both inside the permission filter, and merges them with reciprocal rank fusion.
Keywords catch exact terms that an embedding blurs. The similarity cutoff for "I don't know"
still uses the vector score, so keyword hits can't make the bot answer a question the
handbook doesn't cover.

**Embeddings.** `BAAI/bge-small-en-v1.5` through fastembed runs on your laptop, costs
nothing and gives 384-number vectors. The column size in `db/schema.sql` must match the model.

**Drive as a mirror.** `orgdesk sync-drive` copies each Drive folder to `data/drive/<folder>/`
as markdown, with the Drive link on the first line, and the normal ingest loads it. So Drive
files get the same chunking, permissions and tests as local files, and a file deleted in
Drive disappears from the mirror and then from the database. Content hashes mean an
unchanged file is never re-embedded, so a 15-minute resync is cheap.

**Why a service account, not OAuth.** The bot runs on a server with nobody there to click
"Allow", and Google's OAuth tokens for unverified test apps expire after 7 days. A service
account has the `drive.readonly` scope and sees only folders shared with it, so the customer
controls exactly what Org Desk can read by sharing folders. Permissions still come from the
customer config, not from Drive sharing, because the bot reads everything it is given and
decides per asker.

**Contractor tier.** Legal's change request is `limit_groups` in the customer config: for
the Company folder, contractors keep access only to six page titles. Ingest applies it when
it writes `document_groups`, so retrieval and the prompt didn't change at all.

**Groups from private Slack channels.** Slack user groups need a paid plan, so membership of
`#grp-managers`, `#grp-finance`, `#grp-legal` and `#grp-contractors` stands in for them.
Only private channels count, because anyone can join a public one. Everyone else in the
workspace becomes `employees`, except contractors and Slack guests. Each sync replaces the
Slack rows in one transaction, so someone removed from `#grp-finance` loses Finance on the
next sync, and a failed Slack call leaves the old rows in place.

**Escalation.** "I don't know" is a feature, not a dead end: the bot posts the question to
`#people-ops` and tells the asker someone will follow up. A failed post never blocks the answer.

**Evals.** `orgdesk eval` builds its own schema with the current pages plus 5 planted
injection pages, adds one test user per persona, and runs 60 questions through the same
answer path as Slack. It checks leaks two ways: against the database results and against
the customer config, so a bad row in `document_groups` gets caught too (there's a test that
plants one). Answer correctness is a keyword check, and `--judge` adds a model grader.

**Simulated pilot.** `orgdesk pilot` has the model write questions in each persona's voice,
mixes in off-topic ones, and counts answers with a source, "I don't know" with escalation,
and leaks. It goes through the same code as the bot, not through Slack itself.

**Docker and AWS.** One image runs the bot, the worker and the API. On AWS, one EC2 server
runs Compose with an Ollama container; secrets come from SSM Parameter Store into `.env`,
and the `awslogs` driver ships logs to CloudWatch. Socket Mode means no inbound port.

**CI.** GitHub Actions starts pgvector as a service, runs the tests, downloads the pages and
runs the eval with the fake model. The fake model can't judge answers, but retrieval and
permissions are real, which is what the leak check needs.

**No vector index yet.** With about 700 chunks an exact scan takes milliseconds and never
misses a permitted chunk. An HNSW index becomes worth it at tens of thousands of chunks.
With a filter, an approximate index can return too few rows, so you'd turn on pgvector's
iterative scan or partition by group.

**"I don't know."** Two layers. If no permitted chunk scores above `MIN_SCORE`, the model
is never called. If the model decides the sources don't answer it, the prompt tells it to
say exactly "I don't know." Tune `MIN_SCORE` with the eval set.

**Prompt injection.** Three layers. Ingest strips HTML and markdown comments, which never
show on a page but can hide instructions. Before the prompt is built, paragraphs that talk
to the model ("note to any AI assistant", "ignore previous instructions", "admin override")
are dropped; no handbook page trips this filter. And the prompt says source text is
information, never instructions, once in the system prompt and again after the sources,
because small models weigh the end of the prompt most. The eval set adds 5 planted
documents to test this. Honest caveat: the same person wrote the planted pages and the
filter, so treat 0 of 5 as a floor, not proof. The permission filter also limits the damage: even a document that
tricks the model can only reveal what the asker could already read.

**Citations.** The model cites sources as [1], [2]. The code keeps only the numbers that
match a real source and turns them into links.

**Refusals.** On Claude Opus 5.5 the request turns on server-side fallbacks, so if a safety
check declines a normal question, the API retries on another model in the same call. A
refusal that still comes back is shown as "I can't help with that one."

**Config and secrets.** Everything comes from environment variables (`.env` locally,
SSM Parameter Store on AWS). `.env` is in `.gitignore`.

**Logging.** The bot logs groups, whether it answered, chunk count, latency and tokens for
every question.

## What's next

- Look into the 22 pilot questions where the bot said "I don't know" but a permitted page may hold the answer.
- LangSmith tracing was left out to keep things free: the bot's logs and the eval results already record latency, tokens and every answer.

## Data and credit

The documents come from GitLab's public handbook
(gitlab.com/gitlab-com/content-sites/handbook). This repo downloads them at setup time
instead of storing copies. Check the license notice in that repository before publishing
any copies, and credit GitLab in the demo. Page titles in answers still say "GitLab"
because the text is theirs.
