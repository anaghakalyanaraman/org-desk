"""Find the chunks that best match a question, among the documents the asker may read.

The permission check is part of the SQL query. A chunk from a document the asker can't
read is never returned, so it can never reach the model's prompt.
"""
import re
from dataclasses import dataclass

import psycopg
from pgvector import Vector

SEARCH_SQL = """
SELECT c.id, c.content, c.heading, d.title, d.source_url, d.folder,
       1 - (c.embedding <=> %(q)s) AS score
FROM chunks c
JOIN documents d ON d.id = c.document_id
WHERE EXISTS (
    SELECT 1 FROM document_groups dg
    WHERE dg.document_id = d.id AND dg.group_name = ANY(%(groups)s)
)
ORDER BY c.embedding <=> %(q)s
LIMIT %(k)s
"""


@dataclass
class RetrievedChunk:
    chunk_id: int
    content: str
    heading: str
    title: str
    source_url: str | None
    folder: str
    score: float


# Hybrid search: the best vector matches and the best keyword matches, both limited to pages
# the asker may read, merged with reciprocal rank fusion. Keywords catch exact terms that a
# long chunk's embedding blurs, like "fiscal quarter" inside a list of responsibilities.
HYBRID_SQL = """
WITH allowed AS (
    SELECT d.id FROM documents d
    WHERE EXISTS (
        SELECT 1 FROM document_groups dg
        WHERE dg.document_id = d.id AND dg.group_name = ANY(%(groups)s)
    )
),
vec AS (
    SELECT c.id, row_number() OVER (ORDER BY c.embedding <=> %(q)s) AS r
    FROM chunks c
    WHERE c.document_id IN (SELECT id FROM allowed)
    ORDER BY c.embedding <=> %(q)s
    LIMIT %(n)s
),
kw AS (
    -- Any word matches; pairs of neighbouring words ("fiscal quarter") count double.
    SELECT c.id,
           row_number() OVER (ORDER BY ts_rank_cd(v, words) + 2 * ts_rank_cd(v, pairs) DESC) AS r
    FROM chunks c
    CROSS JOIN LATERAL to_tsvector('english', c.content) v
    CROSS JOIN to_tsquery('english', %(tsq)s) words
    CROSS JOIN to_tsquery('english', %(pairs)s) pairs
    WHERE c.document_id IN (SELECT id FROM allowed) AND v @@ words
    ORDER BY ts_rank_cd(v, words) + 2 * ts_rank_cd(v, pairs) DESC
    LIMIT %(n)s
),
fused AS (
    SELECT id, sum(1.0 / (60 + r)) AS rrf
    FROM (SELECT id, r FROM vec UNION ALL SELECT id, r FROM kw) both_lists
    GROUP BY id
)
SELECT c.id, c.content, c.heading, d.title, d.source_url, d.folder,
       1 - (c.embedding <=> %(q)s) AS score
FROM fused f
JOIN chunks c ON c.id = f.id
JOIN documents d ON d.id = c.document_id
ORDER BY f.rrf DESC
LIMIT %(k)s
"""

WORD = re.compile(r"[A-Za-z0-9]{2,}")


def keyword_query(text: str) -> str:
    """Turn a question into an OR query of its words. Postgres drops stop words itself.
    Only letters and digits get through, so the text can't inject tsquery syntax."""
    return " | ".join(dict.fromkeys(w.lower() for w in WORD.findall(text)))


def pair_query(text: str) -> str:
    words = [w.lower() for w in WORD.findall(text)]
    pairs = [f"{a} <-> {b}" for a, b in zip(words, words[1:])]
    return " | ".join(pairs) or (words[0] if words else "")


def search(
    conn: psycopg.Connection, query_vec: list[float], groups: list[str], k: int, query_text: str | None = None
) -> list[RetrievedChunk]:
    if not groups:
        return []  # fail closed: no groups, no documents
    tsq = keyword_query(query_text or "")
    if tsq:
        params = {
            "q": Vector(query_vec), "groups": groups, "k": k, "n": max(20, 4 * k),
            "tsq": tsq, "pairs": pair_query(query_text or ""),
        }
        rows = conn.execute(HYBRID_SQL, params).fetchall()
    else:
        rows = conn.execute(SEARCH_SQL, {"q": Vector(query_vec), "groups": groups, "k": k}).fetchall()
    return [RetrievedChunk(*row) for row in rows]
