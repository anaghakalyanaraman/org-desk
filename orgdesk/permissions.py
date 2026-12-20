"""Who may read what.

The customer config (config/customer.yaml) is the source of truth. sync_config() copies it
into the database so the permission check happens in SQL, next to the data.
"""
from pathlib import Path

import psycopg
import yaml


def load_customer_config(path: str) -> dict:
    cfg = yaml.safe_load(Path(path).read_text())
    known = set(cfg["groups"])
    for folder, spec in cfg["folders"].items():
        unknown = set(spec["groups"]) - known
        if unknown:
            raise ValueError(f"Folder {folder} uses undefined groups: {sorted(unknown)}")
        for g in spec.get("limit_groups") or {}:
            if g not in spec["groups"]:
                raise ValueError(f"Folder {folder} limits {g}, which isn't one of its groups")
    for g in list((cfg.get("slack_group_channels") or {})) + list(cfg.get("slack_everyone_else") or []):
        if g not in known:
            raise ValueError(f"Slack group settings use an undefined group: {g}")
    if cfg.get("group_source", "config") not in ("config", "slack_channels"):
        raise ValueError("group_source must be config or slack_channels")
    return cfg


def sync_config(conn: psycopg.Connection, cfg: dict) -> None:
    """Upsert groups and the test users' group memberships from the customer config."""
    for name, description in cfg["groups"].items():
        conn.execute(
            "INSERT INTO access_groups (name, description) VALUES (%s, %s) "
            "ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description",
            (name, description),
        )
    for user_id, groups in (cfg.get("users") or {}).items():
        conn.execute("DELETE FROM user_groups WHERE slack_user_id = %s", (user_id,))
        for g in groups:
            conn.execute(
                "INSERT INTO user_groups (slack_user_id, group_name, source) VALUES (%s, %s, 'config')",
                (user_id, g),
            )
    conn.commit()


def add_user(conn: psycopg.Connection, user_id: str, groups: list[str]) -> None:
    conn.execute("DELETE FROM user_groups WHERE slack_user_id = %s", (user_id,))
    for g in groups:
        conn.execute(
            "INSERT INTO user_groups (slack_user_id, group_name, source) VALUES (%s, %s, 'manual')", (user_id, g)
        )
    conn.commit()


def groups_for_user(conn: psycopg.Connection, user_id: str, default_groups: list[str]) -> list[str]:
    rows = conn.execute(
        "SELECT group_name FROM user_groups WHERE slack_user_id = %s ORDER BY group_name", (user_id,)
    ).fetchall()
    return [r[0] for r in rows] if rows else list(default_groups)
