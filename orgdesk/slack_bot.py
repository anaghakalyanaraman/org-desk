"""The Slack bot. Socket Mode means Slack connects out to us over a websocket,
so no public URL or load balancer is needed.

Run with: python -m orgdesk.slack_bot
"""
import logging
import re

from slack_bolt import App
# websocket-client keeps the Socket Mode connection steadier than the built-in client.
from slack_bolt.adapter.socket_mode.websocket_client import SocketModeHandler

from orgdesk.answer import IDK, Answer
from orgdesk.service import OrgDesk

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("orgdesk.slack")
MENTION = re.compile(r"<@[A-Z0-9]+>")


def format_for_slack(answer: Answer) -> str:
    text = answer.text
    if answer.citations:
        lines = []
        for c in answer.citations:
            lines.append(f"[{c.number}] <{c.url}|{c.title}>" if c.url else f"[{c.number}] {c.title}")
        text += "\n\n*Sources*\n" + "\n".join(lines)
    return text


class Escalator:
    """Posts questions Org Desk couldn't answer to a team channel, so a person follows up."""

    def __init__(self, client, channel: str | None):
        self.client = client
        self.channel = (channel or "").lstrip("#")
        self._channel_id: str | None = None

    def channel_id(self) -> str | None:
        if not self.channel:
            return None
        if self._channel_id is None:
            if re.fullmatch(r"[CG][A-Z0-9]{6,}", self.channel):
                self._channel_id = self.channel
            else:
                cursor = None
                while self._channel_id is None:
                    kwargs = {"types": "public_channel,private_channel", "exclude_archived": True, "limit": 1000}
                    resp = self.client.conversations_list(**kwargs, **({"cursor": cursor} if cursor else {}))
                    for ch in resp["channels"]:
                        if ch["name"] == self.channel:
                            self._channel_id = ch["id"]
                    cursor = (resp.get("response_metadata") or {}).get("next_cursor")
                    if not cursor:
                        break
                if self._channel_id is None:
                    log.warning("Escalation channel #%s not found; invite @Org Desk to it", self.channel)
                    return None
        return self._channel_id

    def escalate(self, user_id: str, question: str) -> bool:
        channel_id = self.channel_id()
        if not channel_id:
            return False
        try:
            self.client.chat_postMessage(
                channel=channel_id,
                text=f"<@{user_id}> asked a question the handbook doesn't answer. Can someone follow up?\n> {question}",
            )
            return True
        except Exception:  # an escalation failure must never stop the answer
            log.exception("Escalation to #%s failed", self.channel)
            return False


def respond(desk: OrgDesk, escalator: Escalator, user_id: str, raw_text: str) -> tuple[str, Answer | None, bool]:
    """Return the reply text, the answer and whether the question was escalated."""
    question = MENTION.sub("", raw_text or "").strip()
    if not question:
        return "Ask me a question about company policy.", None, False
    answer = desk.ask(user_id, question)
    escalated = False
    if answer.text == IDK and answer.groups:
        escalated = escalator.escalate(user_id, question)
    text = format_for_slack(answer)
    if escalated:
        text += f" I've passed your question to <#{escalator.channel_id()}>, and someone there will follow up."
    log.info(
        "user=%s groups=%s answered=%s escalated=%s chunks=%d latency_ms=%d tokens_in=%d tokens_out=%d",
        user_id, answer.groups, answer.answered, escalated, len(answer.retrieved),
        answer.latency_ms, answer.input_tokens, answer.output_tokens,
    )
    return text, answer, escalated


def build_app(desk: OrgDesk) -> App:
    app = App(token=desk.settings.slack_bot_token)
    escalator = Escalator(app.client, desk.settings.escalation_channel)

    def handle(user_id: str, raw_text: str, say, thread_ts: str) -> None:
        text, _, _ = respond(desk, escalator, user_id, raw_text)
        say(text=text, thread_ts=thread_ts)

    @app.event("app_mention")
    def on_mention(event, say):
        handle(event["user"], event.get("text", ""), say, event.get("thread_ts") or event["ts"])

    @app.event("message")
    def on_message(event, say):
        # Direct messages only. Skip edits, joins and the bot's own messages.
        if event.get("channel_type") != "im" or event.get("subtype") or event.get("bot_id"):
            return
        handle(event["user"], event.get("text", ""), say, event.get("thread_ts") or event["ts"])

    return app


def main() -> None:
    desk = OrgDesk()
    s = desk.settings
    if not s.slack_bot_token or not s.slack_app_token:
        raise SystemExit("Set SLACK_BOT_TOKEN and SLACK_APP_TOKEN in .env first.")
    SocketModeHandler(build_app(desk), s.slack_app_token).start()


if __name__ == "__main__":
    main()
