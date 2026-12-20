"""Wires settings, embedder, model and database together, so the CLI, the HTTP API
and the Slack bot all answer questions the same way."""
from functools import cached_property

from orgdesk.answer import Answer, answer_question
from orgdesk.config import Settings, get_settings
from orgdesk.db import connect
from orgdesk.embeddings import make_embedder
from orgdesk.llm import make_llm
from orgdesk.permissions import load_customer_config


class OrgDesk:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    @cached_property
    def customer(self) -> dict:
        return load_customer_config(self.settings.customer_config)

    @cached_property
    def embedder(self):
        s = self.settings
        return make_embedder(s.embeddings_provider, s.embedding_model, s.embedding_dim)

    @cached_property
    def llm(self):
        s = self.settings
        return make_llm(s.llm_provider, s.llm_model, s.llm_effort, s.llm_max_tokens, s.anthropic_api_key, s.ollama_url)

    def connect(self):
        return connect(self.settings.database_url)

    def ask(self, user_id: str, question: str) -> Answer:
        with self.connect() as conn:
            return answer_question(
                conn,
                self.embedder,
                self.llm,
                user_id,
                question,
                company=self.customer["company"],
                default_groups=self.customer.get("default_groups") or [],
                top_k=self.settings.top_k,
                min_score=self.settings.min_score,
            )
