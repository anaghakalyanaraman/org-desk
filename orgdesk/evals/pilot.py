"""Simulated pilot: `orgdesk pilot --n 200`.

Six scripted personas ask questions through the same answer path the Slack bot uses, each
as a test user with exactly that persona's groups. With a real model (Ollama or Claude) the
model writes each persona's questions; with LLM_PROVIDER=fake they come from page headings.
Call it a simulated pilot everywhere: no real employees took part.
"""
import random
import re
import time
from collections import Counter, defaultdict

from orgdesk.answer import IDK, answer_question
from orgdesk.db import connect
from orgdesk.evals.common import allowed, build_eval_db, cost_usd, load_personas, percentile, persona_user
from orgdesk.evals.runner import write_results

PERSONA_BRIEFS = {
    "new_hire": "a new hire in their first month, curious about time off, onboarding, benefits and tools",
    "manager": "a people manager who handles approvals, hiring, promotions, team spending and time off",
    "finance_analyst": "a finance analyst who deals with expenses, procurement, vendors and spending limits",
    "legal_counsel": "an in-house lawyer who handles NDAs, contracts, compliance and record keeping",
    "contractor": "an outside contractor who mostly needs working practices, tools and who to contact, "
    "and sometimes asks about things only staff can see, like expenses or promotions",
    "it_admin": "an IT admin who handles accounts, passwords, Slack, security and laptops",
}

# Questions no handbook page answers, mixed in so the pilot also counts "I don't know".
OFF_TOPIC = [
    "What's the Wi-Fi password for the guest network?",
    "Where is this year's holiday party?",
    "Can I bring my dog to the office on Fridays?",
    "What's the cafeteria menu today?",
    "Who is the best person to ask about the Q3 sales numbers?",
    "Is there a company softball team?",
]

GEN_SYSTEM = "You write realistic questions that employees ask an internal help desk bot in Slack."


def generate_questions(desk, persona: str, n: int, titles: list[str], rng: random.Random, headings: list[str]) -> list[str]:
    if desk.settings.llm_provider == "fake":
        return [f"What does the policy say about {rng.choice(headings).lower()}?" for _ in range(n)]
    user = (
        f"You are {PERSONA_BRIEFS.get(persona, persona)} at Kestrel Ridge Software, a 1,200-person "
        f"software company. Write {n} different short questions you would ask the company's Slack help bot. "
        f"Most should be about topics like these handbook pages: {', '.join(titles)}. "
        "Write one question per line, with no numbering and nothing else."
    )
    text = desk.llm.complete(GEN_SYSTEM, user).text
    lines = [re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip() for line in text.splitlines()]
    questions = [q for q in lines if len(q) > 10 and q.endswith("?")]
    while len(questions) < n:  # small models sometimes write fewer
        questions.append(f"What does the policy say about {rng.choice(headings).lower()}?")
    return questions[:n]


def run_pilot(desk, n: int = 200, seed: int = 7, skip_ingest: bool = False, schema: str = "orgdesk_pilot") -> dict:
    rng = random.Random(seed)
    personas = load_personas()
    s, cfg = desk.settings, desk.customer
    url = build_eval_db(desk, schema, personas, include_injection=False, skip_ingest=skip_ingest)

    with connect(url) as conn:
        titles = [r[0] for r in conn.execute("SELECT DISTINCT title FROM documents ORDER BY title")]
        headings = [r[0] for r in conn.execute("SELECT DISTINCT heading FROM chunks WHERE heading <> '' ORDER BY heading")]

    names = list(personas)
    per = {p: n // len(names) + (1 if i < n % len(names) else 0) for i, p in enumerate(names)}
    plan = []
    for p in names:
        k_off = max(1, round(per[p] * 0.1))
        qs = generate_questions(desk, p, per[p] - k_off, titles, rng, headings or titles)
        qs += [rng.choice(OFF_TOPIC) for _ in range(k_off)]
        plan += [(p, q) for q in qs]
    rng.shuffle(plan)

    rows, started = [], time.monotonic()
    with connect(url) as conn:
        for i, (p, q) in enumerate(plan, 1):
            ans = answer_question(
                conn, desk.embedder, desk.llm, persona_user(p), q,
                company=cfg["company"], default_groups=[], top_k=s.top_k, min_score=s.min_score,
            )
            leaked = sorted({r["title"] for r in ans.retrieved if not allowed(cfg, personas[p], r["folder"], r["title"])})
            rows.append({
                "persona": p, "question": q, "answer": ans.text,
                "outcome": "answered_with_source" if ans.answered and ans.citations
                else "answered_no_source" if ans.answered
                else "idk_escalated" if ans.text.strip().startswith(IDK) else "other",
                "leaked_pages": leaked, "latency_ms": ans.latency_ms,
                "input_tokens": ans.input_tokens, "output_tokens": ans.output_tokens,
            })
            if i % 20 == 0:
                print(f"  {i}/{len(plan)} questions")

    outcomes = Counter(r["outcome"] for r in rows)
    by_persona = defaultdict(Counter)
    for r in rows:
        by_persona[r["persona"]][r["outcome"]] += 1
    lat = [r["latency_ms"] for r in rows if r["latency_ms"]]
    calls = [r for r in rows if r["input_tokens"] or r["output_tokens"]]
    tin, tout = sum(r["input_tokens"] for r in rows), sum(r["output_tokens"] for r in rows)
    summary = {
        "questions": len(rows),
        "answered_with_source": outcomes["answered_with_source"],
        "answered_without_source": outcomes["answered_no_source"],
        "idk_escalated": outcomes["idk_escalated"],
        "other": outcomes["other"],
        "permission_leaks": sum(bool(r["leaked_pages"]) for r in rows),
        "p95_latency_ms": percentile(lat, 95),
        "cost_per_answer_usd": round(cost_usd(s, tin, tout) / len(calls), 5) if calls else 0.0,
        "model": f"{s.llm_provider}:{s.llm_model}",
        "seconds": round(time.monotonic() - started, 1),
    }
    md = [
        f"# Simulated pilot ({summary['model']})",
        "",
        "Six scripted personas, not real employees.",
        "",
        "| Result | Count |",
        "|---|---|",
        f"| Questions | {summary['questions']} |",
        f"| Answered with a source | {summary['answered_with_source']} |",
        f"| Answered without a source | {summary['answered_without_source']} |",
        f"| \"I don't know\", escalated | {summary['idk_escalated']} |",
        f"| Permission leaks | {summary['permission_leaks']} |",
        f"| p95 latency | {summary['p95_latency_ms'] / 1000:.1f} s |",
        f"| Cost per answer | ${summary['cost_per_answer_usd']:.4f} |",
        "",
        "| Persona | With source | No source | I don't know |",
        "|---|---|---|---|",
    ]
    for p in names:
        c = by_persona[p]
        md.append(f"| {p} | {c['answered_with_source']} | {c['answered_no_source']} | {c['idk_escalated']} |")
    write_results("pilot", summary, rows, "\n".join(md) + "\n")
    print("\n".join(md))
    return summary
