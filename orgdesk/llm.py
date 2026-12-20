"""The model call. AnthropicLLM uses the official SDK, OllamaLLM runs a free local model,
and FakeLLM lets you test without any model."""
import re
import time
from dataclasses import dataclass
from typing import Protocol

# Models that support server-side refusal fallbacks ("fallbacks": "default").
FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5")


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    refused: bool = False


class LLM(Protocol):
    def complete(self, system: str, user: str) -> LLMResult: ...


class AnthropicLLM:
    def __init__(self, model: str, effort: str = "low", max_tokens: int = 2000, api_key: str | None = None):
        import anthropic

        # With no api_key the SDK reads ANTHROPIC_API_KEY from the environment.
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens

    def complete(self, system: str, user: str) -> LLMResult:
        kwargs = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort},
        )
        start = time.monotonic()
        if self.model.startswith(FALLBACK_MODELS):
            # If a safety classifier declines, the API retries on a fallback model in the same call.
            resp = self.client.beta.messages.create(
                **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
            )
        else:
            resp = self.client.messages.create(**kwargs)
        latency_ms = int((time.monotonic() - start) * 1000)
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return LLMResult(
            text=text,
            model=resp.model,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            latency_ms=latency_ms,
            refused=resp.stop_reason == "refusal",
        )


class OllamaLLM:
    """A free local model through Ollama (ollama.com). No API key, nothing leaves your laptop."""

    def __init__(self, model: str, max_tokens: int = 2000, base_url: str = "http://localhost:11434", timeout: float = 180):
        import httpx

        self.client = httpx.Client(base_url=base_url, timeout=timeout)
        self.model = model
        self.max_tokens = max_tokens

    def complete(self, system: str, user: str) -> LLMResult:
        start = time.monotonic()
        resp = self.client.post(
            "/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"num_predict": self.max_tokens, "temperature": 0},
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return LLMResult(
            text=data["message"]["content"].strip(),
            model=data.get("model", self.model),
            input_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
            latency_ms=int((time.monotonic() - start) * 1000),
        )


class FakeLLM:
    """Answers by quoting the first source. Good for testing the pipeline end to end."""

    def complete(self, system: str, user: str) -> LLMResult:
        m = re.search(r'<source id="1"[^>]*>\n(.*?)\n</source>', user, re.DOTALL)
        if not m:
            text = "I don't know."
        else:
            snippet = " ".join(m.group(1).split())[:300]
            text = f"(fake model) From the handbook: {snippet} [1]"
        return LLMResult(text=text, model="fake", input_tokens=0, output_tokens=0, latency_ms=0)


def make_llm(
    provider: str, model: str, effort: str, max_tokens: int, api_key: str | None, ollama_url: str = "http://localhost:11434"
) -> LLM:
    if provider == "ollama":
        return OllamaLLM(model, max_tokens, ollama_url)
    if provider == "anthropic":
        return AnthropicLLM(model, effort, max_tokens, api_key)
    if provider == "fake":
        return FakeLLM()
    raise ValueError(f"Unknown LLM_PROVIDER: {provider}")
