-- Org Desk schema. Safe to run more than once.
-- The embedding size (384) must match the embedding model (bge-small-en-v1.5 gives 384).

CREATE EXTENSION IF NOT EXISTS vector;

-- Groups that can be granted access to documents (employees, finance, legal, ...).
CREATE TABLE IF NOT EXISTS access_groups (
    name        text PRIMARY KEY,
    description text NOT NULL DEFAULT ''
);

-- One row per handbook page.
CREATE TABLE IF NOT EXISTS documents (
    id           bigserial PRIMARY KEY,
    folder       text NOT NULL,            -- company, finance or legal
    path         text NOT NULL UNIQUE,     -- path on disk, relative to the handbook dir
    title        text NOT NULL,
    source_url   text,
    content_hash text NOT NULL,            -- lets ingest skip pages that did not change
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- Which groups may read which document. Permissions live on the document, not the chunk,
-- so changing who can read a page is a one-row change with no re-embedding.
CREATE TABLE IF NOT EXISTS document_groups (
    document_id bigint NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    group_name  text   NOT NULL REFERENCES access_groups(name) ON DELETE CASCADE,
    PRIMARY KEY (document_id, group_name)
);

-- Pieces of each page, with their embeddings.
CREATE TABLE IF NOT EXISTS chunks (
    id          bigserial PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index int    NOT NULL,
    heading     text   NOT NULL DEFAULT '',
    content     text   NOT NULL,
    embedding   vector(384) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_document_id_idx ON chunks(document_id);
-- Keyword half of the hybrid search.
CREATE INDEX IF NOT EXISTS chunks_fts_idx ON chunks USING gin (to_tsvector('english', content));

-- Which groups each Slack user belongs to. source says where the row came from:
-- config (config/customer.yaml), slack (private channel membership) or manual (add-user).
CREATE TABLE IF NOT EXISTS user_groups (
    slack_user_id text NOT NULL,
    group_name    text NOT NULL REFERENCES access_groups(name) ON DELETE CASCADE,
    source        text NOT NULL DEFAULT 'config',
    PRIMARY KEY (slack_user_id, group_name)
);
-- For databases created before the source column existed. Run `orgdesk init-db` once.
ALTER TABLE user_groups ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'config';

-- No vector index yet: with a few thousand chunks an exact scan takes milliseconds and
-- never misses a permitted chunk. See the README for when to add HNSW.
