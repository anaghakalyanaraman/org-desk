"""Contractor tier, groups read from private Slack channels, and escalation of "I don't know"."""
import shutil

import pytest

from orgdesk.answer import IDK, Answer
from orgdesk.db import connect
from orgdesk.ingest.load import groups_for_document, ingest
from orgdesk.permissions import groups_for_user, load_customer_config, sync_config
from orgdesk.retrieval import search
from orgdesk.slack_bot import Escalator, respond
from orgdesk.slack_groups import read_channel_groups, store_slack_groups

from .conftest import FIXTURES

# ---------- contractor tier ----------

TIER_SPEC = {"groups": ["employees", "contractors"], "limit_groups": {"contractors": {"titles": ["Slack", "Zoom"]}}}


def test_limit_groups_keeps_contractors_to_listed_titles():
    assert groups_for_document(TIER_SPEC, "Slack") == ["employees", "contractors"]
    assert groups_for_document(TIER_SPEC, "  zoom ") == ["employees", "contractors"]
    assert groups_for_document(TIER_SPEC, "Promotions and Transfers") == ["employees"]


def test_tier_applies_in_the_database(tmp_path, customer, embedder, empty_db_url):
    root = tmp_path / "docs"
    shutil.copytree(FIXTURES / "handbook", root)
    (root / "company" / "slack.md").write_text("---\ntitle: Slack\n---\n# Slack\n\nUse threads for every reply.\n")
    cfg = {
        **customer,
        "folders": {
            **customer["folders"],
            "company": {"groups": ["employees", "contractors"], "limit_groups": {"contractors": {"titles": ["Slack"]}}},
        },
    }
    with connect(empty_db_url) as conn:
        sync_config(conn, cfg)
        ingest(conn, embedder, str(root), cfg)

        def titles(user_id):
            groups = groups_for_user(conn, user_id, [])
            return {c.title for c in search(conn, embedder.embed_query("time off slack threads"), groups, k=10)}

        assert titles("U_CONTRACTOR") == {"Slack"}  # not the Time Off page
        assert {"Slack", "Time Off"} <= titles("U_EMP")


def test_config_rejects_limit_on_a_group_the_folder_lacks(tmp_path):
    bad = (FIXTURES / "customer.yaml").read_text().replace(
        "legal: {groups: [legal]}", "legal: {groups: [legal], limit_groups: {contractors: {titles: [x]}}}"
    )
    path = tmp_path / "customer.yaml"
    path.write_text(bad)
    with pytest.raises(ValueError):
        load_customer_config(str(path))


# ---------- groups from private Slack channels ----------


class FakeSlack:
    def __init__(self):
        self.posted = []

    def conversations_list(self, **kw):
        assert "public_channel" not in kw["types"] or "private_channel" in kw["types"]
        return {
            "channels": [
                {"id": "G_FIN", "name": "grp-finance"},
                {"id": "G_LEG", "name": "grp-legal"},
                {"id": "G_CON", "name": "grp-contractors"},
                {"id": "C_OPS", "name": "people-ops"},
            ]
        }

    def conversations_members(self, channel, **kw):
        return {"members": {"G_FIN": ["U_FAY", "U_BOT"], "G_LEG": ["U_LEO"], "G_CON": ["U_CASS"]}[channel]}

    def users_list(self, **kw):
        return {
            "members": [
                {"id": "U_NINA"},
                {"id": "U_FAY"},
                {"id": "U_LEO"},
                {"id": "U_CASS"},
                {"id": "U_GUEST", "is_restricted": True},
                {"id": "U_GONE", "deleted": True},
                {"id": "U_BOT", "is_bot": True},
                {"id": "USLACKBOT"},
            ]
        }

    def chat_postMessage(self, **kw):
        self.posted.append(kw)


CHANNELS = {"finance": "grp-finance", "legal": "grp-legal", "contractors": "grp-contractors"}


def test_channel_membership_becomes_groups():
    groups = read_channel_groups(FakeSlack(), CHANNELS, ["employees"])
    assert groups == {
        "U_NINA": {"employees"},
        "U_FAY": {"employees", "finance"},
        "U_LEO": {"employees", "legal"},
        "U_CASS": {"contractors"},  # contractors don't also become employees
    }  # guests, deleted users and bots get nothing


def test_missing_channel_is_an_error():
    with pytest.raises(RuntimeError, match="grp-managers"):
        read_channel_groups(FakeSlack(), {**CHANNELS, "managers": "grp-managers"}, ["employees"])


def test_slack_groups_replace_old_rows_but_not_config_users(customer, empty_db_url):
    with connect(empty_db_url) as conn:
        sync_config(conn, customer)  # U_EMP is a config user with [employees]
        store_slack_groups(conn, {"U_X": {"employees", "finance"}, "U_EMP": {"legal"}}, customer["users"])
        assert groups_for_user(conn, "U_X", []) == ["employees", "finance"]
        assert groups_for_user(conn, "U_EMP", []) == ["employees"]  # the config wins
        store_slack_groups(conn, {"U_X": {"employees"}}, customer["users"])  # removed from #grp-finance
        assert groups_for_user(conn, "U_X", []) == ["employees"]


# ---------- escalation ----------


class FakeDesk:
    def __init__(self, answer):
        self.answer = answer

    def ask(self, user_id, question):
        return self.answer


def test_idk_is_escalated_to_the_team_channel():
    slack = FakeSlack()
    desk = FakeDesk(Answer("q", IDK, False, groups=["employees"]))
    text, _, escalated = respond(desk, Escalator(slack, "#people-ops"), "U_NINA", "<@UBOT> Is there a gym stipend?")
    assert escalated
    assert slack.posted[0]["channel"] == "C_OPS"
    assert "Is there a gym stipend?" in slack.posted[0]["text"] and "<@U_NINA>" in slack.posted[0]["text"]
    assert text.startswith(IDK) and "<#C_OPS>" in text


def test_answers_and_unknown_users_are_not_escalated():
    slack = FakeSlack()
    esc = Escalator(slack, "people-ops")
    respond(FakeDesk(Answer("q", "Two weeks [1].", True, groups=["employees"])), esc, "U_NINA", "time off?")
    respond(FakeDesk(Answer("q", "Ask an admin to add you.", False)), esc, "U_NEW", "time off?")
    assert slack.posted == []


def test_no_channel_means_no_escalation():
    slack = FakeSlack()
    _, _, escalated = respond(FakeDesk(Answer("q", IDK, False, groups=["employees"])), Escalator(slack, None), "U", "x")
    assert not escalated and slack.posted == []


def test_escalation_failure_still_answers():
    class Broken(FakeSlack):
        def chat_postMessage(self, **kw):
            raise RuntimeError("not_in_channel")

    text, _, escalated = respond(FakeDesk(Answer("q", IDK, False, groups=["employees"])), Escalator(Broken(), "C_OPS1234"), "U", "x")
    assert not escalated and text == IDK


