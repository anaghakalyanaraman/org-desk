"""Command line tools.

  orgdesk init-db          create tables
  orgdesk fetch            download the handbook slice into data/handbook
  orgdesk sync-drive       copy the customer's Google Drive folders into data/drive
  orgdesk ingest           sync groups and users, then chunk and embed the pages
  orgdesk sync-slack-groups read groups from private Slack channels (group_source: slack_channels)
  orgdesk sync [--every N] sync-drive and Slack groups when turned on, then ingest; repeat every N minutes
  orgdesk eval             run the eval set in a separate schema and print the metrics
  orgdesk pilot            run the simulated pilot: persona questions through the same answer path
  orgdesk add-user ID G..  give a Slack user ID some groups
  orgdesk ask ID "..."     ask a question as that user
"""
import argparse
import json
import time

from orgdesk.db import init_db
from orgdesk.ingest.drive import GoogleDriveClient, sync_drive
from orgdesk.ingest.fetch_handbook import fetch
from orgdesk.ingest.load import ingest
from orgdesk.permissions import add_user, sync_config
from orgdesk.slack_groups import sync_slack_groups
from orgdesk.service import OrgDesk


def slack_client(settings):
    from slack_sdk import WebClient

    if not settings.slack_bot_token:
        raise SystemExit("Set SLACK_BOT_TOKEN in .env first.")
    return WebClient(token=settings.slack_bot_token)


def main() -> None:
    parser = argparse.ArgumentParser(prog="orgdesk")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    sub.add_parser("fetch")
    p_ingest = sub.add_parser("ingest")
    p_ingest.add_argument("--force", action="store_true", help="re-chunk and re-embed every page")
    sub.add_parser("sync-drive")
    sub.add_parser("sync-slack-groups")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("--questions", default="evals/questions.yaml")
    p_eval.add_argument("--judge", action="store_true", help="also grade answers with the model (slower)")
    p_eval.add_argument("--fail-on-leak", action="store_true", help="exit 1 on any permission leak (for CI)")
    p_eval.add_argument("--skip-ingest", action="store_true", help="reuse the eval schema from the last run")
    p_pilot = sub.add_parser("pilot")
    p_pilot.add_argument("--n", type=int, default=200, help="number of questions")
    p_pilot.add_argument("--seed", type=int, default=7)
    p_pilot.add_argument("--skip-ingest", action="store_true", help="reuse the eval schema from the last run")
    p_sync = sub.add_parser("sync")
    p_sync.add_argument("--every", type=float, default=0, help="repeat every N minutes (the plan uses 15)")
    p_user = sub.add_parser("add-user")
    p_user.add_argument("user_id")
    p_user.add_argument("groups", nargs="+")
    p_ask = sub.add_parser("ask")
    p_ask.add_argument("user_id")
    p_ask.add_argument("question")
    p_ask.add_argument("--json", action="store_true", help="print the full answer record")
    args = parser.parse_args()

    desk = OrgDesk()
    s = desk.settings

    if args.cmd == "init-db":
        init_db(s.database_url)
        print("Tables ready.")
    elif args.cmd == "fetch":
        n = fetch(s.handbook_pages, s.handbook_dir)
        print(f"Saved {n} pages to {s.handbook_dir}")
    elif args.cmd == "sync-drive":
        stats = sync_drive(GoogleDriveClient(s.google_credentials_file), desk.customer, s.drive_dir)
        print(f"Drive sync done: {stats}")
    elif args.cmd == "ingest":
        with desk.connect() as conn:
            sync_config(conn, desk.customer)
            stats = ingest(conn, desk.embedder, s.documents_dir, desk.customer, force=args.force)
        print(f"Ingest done: {stats}")
    elif args.cmd == "sync-slack-groups":
        with desk.connect() as conn:
            sync_config(conn, desk.customer)
            n = sync_slack_groups(conn, slack_client(s), desk.customer)
        print(f"Stored {n} group memberships from Slack")
    elif args.cmd == "eval":
        from orgdesk.evals.runner import run_eval

        ok = run_eval(desk, args.questions, judge=args.judge, skip_ingest=args.skip_ingest)
        if args.fail_on_leak and not ok:
            raise SystemExit(1)
    elif args.cmd == "pilot":
        from orgdesk.evals.pilot import run_pilot

        run_pilot(desk, n=args.n, seed=args.seed, skip_ingest=args.skip_ingest)
    elif args.cmd == "sync":
        while True:
            try:
                if s.documents_source == "drive":
                    client = GoogleDriveClient(s.google_credentials_file)
                    print(f"Drive sync: {sync_drive(client, desk.customer, s.drive_dir)}")
                with desk.connect() as conn:
                    sync_config(conn, desk.customer)
                    if desk.customer.get("group_source") == "slack_channels":
                        print(f"Slack groups: {sync_slack_groups(conn, slack_client(s), desk.customer)} rows")
                    print(f"Ingest: {ingest(conn, desk.embedder, s.documents_dir, desk.customer)}")
            except Exception as exc:  # keep the worker alive; the next round tries again
                if not args.every:
                    raise
                print(f"Sync failed, trying again next round: {exc}")
            if not args.every:
                break
            time.sleep(args.every * 60)
    elif args.cmd == "add-user":
        with desk.connect() as conn:
            sync_config(conn, desk.customer)
            add_user(conn, args.user_id, args.groups)
        print(f"{args.user_id} -> {args.groups}")
    elif args.cmd == "ask":
        answer = desk.ask(args.user_id, args.question)
        if args.json:
            print(json.dumps(answer.to_dict(), indent=2))
        else:
            print(answer.text)
            for c in answer.citations:
                print(f"  [{c.number}] {c.title} {c.url or ''}")
            print(f"  (groups={answer.groups}, chunks={len(answer.retrieved)}, {answer.latency_ms} ms)")


if __name__ == "__main__":
    main()
