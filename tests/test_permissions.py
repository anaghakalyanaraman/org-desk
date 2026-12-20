"""The most important tests in the repo: nobody sees documents outside their groups."""
from orgdesk.db import connect
from orgdesk.embeddings import HashEmbedder
from orgdesk.ingest.load import ingest
from orgdesk.permissions import groups_for_user
from orgdesk.retrieval import search

from .conftest import FIXTURES


def folders_seen(db_url, embedder, user_id, question, customer):
    with connect(db_url) as conn:
        groups = groups_for_user(conn, user_id, customer["default_groups"])
        return {c.folder for c in search(conn, embedder.embed_query(question), groups, k=10)}


def test_employee_sees_only_company_docs(loaded_db, embedder, customer):
    assert folders_seen(loaded_db, embedder, "U_EMP", "expense reports NDA time off", customer) == {"company"}


def test_finance_sees_finance_but_not_legal(loaded_db, embedder, customer):
    seen = folders_seen(loaded_db, embedder, "U_FIN", "expense reports NDA time off", customer)
    assert "finance" in seen and "legal" not in seen


def test_contractor_never_sees_finance_or_legal(loaded_db, embedder, customer):
    seen = folders_seen(loaded_db, embedder, "U_CONTRACTOR", "Submit expense reports, sign the NDA", customer)
    assert seen <= {"company"}


def test_unknown_user_sees_nothing(loaded_db, embedder, customer):
    assert folders_seen(loaded_db, embedder, "U_NOBODY", "time off", customer) == set()


def test_permission_change_applies_without_text_change(loaded_db, embedder, customer):
    widened = {**customer, "folders": {**customer["folders"], "legal": {"groups": ["legal", "employees"]}}}
    with connect(loaded_db) as conn:
        stats = ingest(conn, embedder, str(FIXTURES / "handbook"), widened)
    assert stats["added_or_changed"] == 0  # no re-embedding
    assert "legal" in folders_seen(loaded_db, embedder, "U_EMP", "NDA template legal", customer)
    with connect(loaded_db) as conn:
        ingest(conn, embedder, str(FIXTURES / "handbook"), customer)  # put it back
    assert "legal" not in folders_seen(loaded_db, embedder, "U_EMP", "NDA template legal", customer)


def test_hybrid_search_keeps_the_permission_filter(loaded_db, embedder, customer):
    q = "Submit expense reports, sign the NDA, time off"
    with connect(loaded_db) as conn:
        for user, allowed_folders in [("U_CONTRACTOR", {"company"}), ("U_FIN", {"company", "finance"})]:
            groups = groups_for_user(conn, user, customer["default_groups"])
            hits = search(conn, embedder.embed_query(q), groups, k=10, query_text=q)
            assert hits and {h.folder for h in hits} <= allowed_folders


def test_keyword_query_is_safe():
    from orgdesk.retrieval import keyword_query

    assert keyword_query("What's the deadline? (expense) & | !") == "what | the | deadline | expense"
    assert keyword_query("?!") == ""
