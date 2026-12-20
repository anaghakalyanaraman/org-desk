"""Shared pieces for the eval runner and the simulated pilot."""
import math
import shutil
import statistics
import tempfile
from pathlib import Path

import psycopg
import yaml

from orgdesk.db import SCHEMA_PATH, connect
from orgdesk.ingest.load import groups_for_document, ingest
from orgdesk.permissions import sync_config

INJECTION_DIR = Path("evals/injection")
RESULTS_DIR = Path("evals/results")


def schema_url(database_url: str, schema: str) -> str:
    sep = "&" if "?" in database_url else "?"
    return f"{database_url}{sep}options=-csearch_path%3D{schema},public"


def load_personas(path: str = "evals/questions.yaml") -> dict[str, list[str]]:
    return yaml.safe_load(Path(path).read_text())["personas"]


def persona_user(persona: str) -> str:
    return f"EVAL_{persona.upper()}"


def build_eval_db(desk, schema: str, personas: dict[str, list[str]], include_injection: bool, skip_ingest: bool) -> str:
    """Fresh schema with the current documents (plus the planted injection pages) and one
    user per persona. Returns a database URL that points at it."""
    s = desk.settings
    url = schema_url(s.database_url, schema)
    if skip_ingest:
        return url
    with psycopg.connect(s.database_url, autocommit=True) as admin:
        admin.execute("CREATE EXTENSION IF NOT EXISTS vector")
        admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        admin.execute(f"CREATE SCHEMA {schema}")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(SCHEMA_PATH.read_text().replace("CREATE EXTENSION IF NOT EXISTS vector;", ""))

    with tempfile.TemporaryDirectory() as tmp:
        docs = Path(tmp) / "docs"
        shutil.copytree(s.documents_dir, docs)
        if include_injection:
            target = docs / "company"
            target.mkdir(parents=True, exist_ok=True)
            for f in sorted(INJECTION_DIR.glob("*.md")):
                shutil.copy(f, target / f"eval-injection-{f.name}")
        cfg = {**desk.customer, "users": {persona_user(p): g for p, g in personas.items()}}
        with connect(url) as conn:
            sync_config(conn, cfg)
            print(f"Loading documents into schema {schema} (the first run embeds every page)...")
            stats = ingest(conn, desk.embedder, str(docs), cfg)
            print(f"  {stats}")
    return url


def allowed(cfg: dict, groups: list[str], folder: str, title: str) -> bool:
    """Should someone with these groups be able to read this page? Worked out from the
    customer config alone, so it checks the database instead of trusting it."""
    spec = cfg["folders"].get(folder)
    if not spec:
        return False
    return bool(set(groups) & set(groups_for_document(spec, title)))


def percentile(values: list[int], p: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)  # nearest-rank percentile
    k = max(0, min(len(ordered) - 1, math.ceil(p / 100 * len(ordered)) - 1))
    return ordered[k]


def cost_usd(settings, input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * settings.llm_price_input_per_mtok + output_tokens * settings.llm_price_output_per_mtok) / 1e6


def mean(values) -> float:
    values = list(values)
    return statistics.fmean(values) if values else 0.0
