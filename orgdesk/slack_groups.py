"""Read who is in which group from Slack.

Slack's user groups need a paid plan, so a free workspace uses private channels instead:
one private channel per group (#grp-finance, #grp-legal ...), with Org Desk invited to each.
Only private channels count, because anyone can join a public channel and give themselves access.

Set group_source: slack_channels in config/customer.yaml, then run `orgdesk sync-slack-groups`
(or `orgdesk sync`, which does it every round).
"""
from collections import defaultdict

import psycopg


def _paged(call, key: str, **kwargs) -> list[dict]:
    items, cursor = [], None
    while True:
        resp = call(cursor=cursor, limit=1000, **kwargs) if cursor else call(limit=1000, **kwargs)
        items.extend(resp[key])
        cursor = (resp.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return items


def read_channel_groups(client, channel_map: dict[str, str], everyone_else: list[str]) -> dict[str, set[str]]:
    """Return {slack_user_id: {groups}} from private channel membership.

    Members of a channel get that channel's group. Every other full member of the workspace
    also gets everyone_else (usually employees), except people in the contractors channel
    and Slack guests, who get only their channel groups.
    """
    channels = _paged(client.conversations_list, "channels", types="private_channel", exclude_archived=True)
    name_to_id = {c["name"]: c["id"] for c in channels}
    missing = sorted(n for n in channel_map.values() if n not in name_to_id)
    if missing:
        raise RuntimeError(
            f"Org Desk can't see these private channels: {missing}. "
            "Create them as private channels and /invite @Org Desk to each."
        )

    users = _paged(client.users_list, "members")
    bots = {u["id"] for u in users if u.get("is_bot") or u["id"] == "USLACKBOT"}

    groups: dict[str, set[str]] = defaultdict(set)
    for group, name in channel_map.items():
        for uid in _paged(client.conversations_members, "members", channel=name_to_id[name]):
            if uid not in bots:
                groups[uid].add(group)

    for u in users:
        if u["id"] in bots or u.get("deleted"):
            continue
        if u.get("is_restricted") or u.get("is_ultra_restricted"):
            continue  # Slack guests get only what their channels give them
        if "contractors" in groups[u["id"]]:
            continue
        groups[u["id"]].update(everyone_else)
    return {uid: g for uid, g in groups.items() if g}


def store_slack_groups(conn: psycopg.Connection, groups: dict[str, set[str]], config_users: dict) -> int:
    """Replace every Slack-sourced row in one transaction. Users listed in the customer
    config keep their config groups instead, so a test setup can't be overwritten."""
    count = 0
    with conn.transaction():
        conn.execute("DELETE FROM user_groups WHERE source = 'slack'")
        for uid, gs in groups.items():
            if uid in (config_users or {}):
                continue
            for g in sorted(gs):
                conn.execute(
                    "INSERT INTO user_groups (slack_user_id, group_name, source) VALUES (%s, %s, 'slack') "
                    "ON CONFLICT DO NOTHING",
                    (uid, g),
                )
                count += 1
    conn.commit()
    return count


def sync_slack_groups(conn: psycopg.Connection, client, cfg: dict) -> int:
    channel_map = cfg.get("slack_group_channels") or {}
    if not channel_map:
        raise RuntimeError("Add slack_group_channels to the customer config first.")
    groups = read_channel_groups(client, channel_map, cfg.get("slack_everyone_else") or [])
    return store_slack_groups(conn, groups, cfg.get("users") or {})
