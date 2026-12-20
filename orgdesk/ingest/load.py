"""Load the local handbook folders into Postgres: documents, their groups, and chunk embeddings."""
import hashlib
from pathlib import Path

import psycopg
from pgvector import Vector

from orgdesk.embeddings import Embedder
from orgdesk.ingest.fetch_handbook import SOURCE_PREFIX
from orgdesk.ingest.markdown import chunk_page, parse_page


def groups_for_document(spec: dict, title: str) -> list[str]:
    """The groups that may read one document of a folder.

    A folder can limit some groups to a few of its pages by title (the contractor tier):

        limit_groups:
          contractors:
            titles: ["Slack", "Zoom"]
    """
    limits = spec.get("limit_groups") or {}
    allowed = []
    for g in spec["groups"]:
        if g in limits:
            titles = {t.strip().lower() for t in limits[g].get("titles", [])}
            if title.strip().lower() not in titles:
                continue
        allowed.append(g)
    return allowed


def ingest(
    conn: psycopg.Connection, embedder: Embedder, handbook_dir: str, cfg: dict, force: bool = False
) -> dict:
    """Set force=True to re-chunk and re-embed every page, for example after changing the chunker."""
    stats = {"added_or_changed": 0, "unchanged": 0, "removed": 0, "chunks": 0}
    seen: set[str] = set()
    root = Path(handbook_dir)

    for folder, spec in cfg["folders"].items():
        folder_dir = root / folder
        if not folder_dir.is_dir():
            print(f"  no folder {folder_dir}, skipping")
            continue
        for file in sorted(folder_dir.glob("*.md")):
            rel = str(file.relative_to(root))
            seen.add(rel)
            raw = file.read_text()
            source_url = None
            if raw.startswith(SOURCE_PREFIX):
                first, _, raw = raw.partition("\n")
                source_url = first.removeprefix(SOURCE_PREFIX).removesuffix(" -->").strip()
            content_hash = hashlib.sha256(raw.encode()).hexdigest()

            row = conn.execute(
                "SELECT id, content_hash, title FROM documents WHERE path = %s", (rel,)
            ).fetchone()
            if row and row[1] == content_hash and not force:
                doc_id, title = row[0], row[2]
                stats["unchanged"] += 1
            else:
                title, body = parse_page(raw, fallback_title=file.stem)
                chunks = chunk_page(title, body)
                vectors = embedder.embed_passages([c.content for c in chunks]) if chunks else []
                doc_id = conn.execute(
                    "INSERT INTO documents (folder, path, title, source_url, content_hash) "
                    "VALUES (%s, %s, %s, %s, %s) "
                    "ON CONFLICT (path) DO UPDATE SET folder = EXCLUDED.folder, title = EXCLUDED.title, "
                    "source_url = EXCLUDED.source_url, content_hash = EXCLUDED.content_hash, updated_at = now() "
                    "RETURNING id",
                    (folder, rel, title, source_url, content_hash),
                ).fetchone()[0]
                conn.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))
                for chunk, vec in zip(chunks, vectors):
                    conn.execute(
                        "INSERT INTO chunks (document_id, chunk_index, heading, content, embedding) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (doc_id, chunk.index, chunk.heading, chunk.content, Vector(vec)),
                    )
                stats["added_or_changed"] += 1
                stats["chunks"] += len(chunks)

            # Always reset the document's groups, so a permission change in the config
            # takes effect on the next ingest even when the page text did not change.
            conn.execute("DELETE FROM document_groups WHERE document_id = %s", (doc_id,))
            for g in groups_for_document(spec, title):
                conn.execute(
                    "INSERT INTO document_groups (document_id, group_name) VALUES (%s, %s)", (doc_id, g)
                )

    # Pages that disappeared from disk (or from the config) are removed with their chunks.
    for doc_id, path in conn.execute("SELECT id, path FROM documents").fetchall():
        if path not in seen:
            conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
            stats["removed"] += 1

    conn.commit()
    return stats
