"""Database tests run in a throwaway schema, so they never touch your real data.

They need Postgres with pgvector. Start it with `docker compose up -d db`.
Set TEST_DATABASE_URL to point somewhere else; by default the local compose database is used.
"""
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest

from orgdesk.db import SCHEMA_PATH, connect
from orgdesk.embeddings import HashEmbedder
from orgdesk.ingest.load import ingest
from orgdesk.permissions import load_customer_config, sync_config

FIXTURES = Path(__file__).parent / "fixtures"
BASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://orgdesk:orgdesk@localhost:5432/orgdesk")


@contextmanager
def make_schema():
    """A new, empty schema with the Org Desk tables, dropped afterwards."""
    schema = "test_" + uuid.uuid4().hex[:8]
    try:
        admin = psycopg.connect(BASE_URL, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("Postgres not reachable; start it with `docker compose up -d db`")
    admin.execute("CREATE EXTENSION IF NOT EXISTS vector")
    admin.execute(f"CREATE SCHEMA {schema}")
    sep = "&" if "?" in BASE_URL else "?"
    url = f"{BASE_URL}{sep}options=-csearch_path%3D{schema},public"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(SCHEMA_PATH.read_text().replace("CREATE EXTENSION IF NOT EXISTS vector;", ""))
    try:
        yield url
    finally:
        admin.execute(f"DROP SCHEMA {schema} CASCADE")
        admin.close()


@pytest.fixture(scope="session")
def db_url():
    with make_schema() as url:
        yield url


@pytest.fixture
def empty_db_url():
    """A database of its own, for tests that ingest a different set of documents."""
    with make_schema() as url:
        yield url


@pytest.fixture(scope="session")
def customer():
    return load_customer_config(str(FIXTURES / "customer.yaml"))


@pytest.fixture(scope="session")
def embedder():
    return HashEmbedder(384)


@pytest.fixture(scope="session")
def loaded_db(db_url, customer, embedder):
    with connect(db_url) as conn:
        sync_config(conn, customer)
        stats = ingest(conn, embedder, str(FIXTURES / "handbook"), customer)
    assert stats["added_or_changed"] == 3
    return db_url
