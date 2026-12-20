from types import SimpleNamespace

from orgdesk.answer import Answer, Citation
from orgdesk.llm import AnthropicLLM, OllamaLLM
from orgdesk.slack_bot import format_for_slack


def fake_response(text="Answer [1]", stop_reason="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=100, output_tokens=20),
        stop_reason=stop_reason,
    )


def test_anthropic_request_shape(monkeypatch):
    llm = AnthropicLLM("claude-opus-5-5", effort="low", api_key="test-key")
    captured = {}
    monkeypatch.setattr(llm.client.beta.messages, "create", lambda **kw: captured.update(kw) or fake_response())
    result = llm.complete("system prompt", "question")
    assert captured["model"] == "claude-opus-5-5"
    assert captured["output_config"] == {"effort": "low"}
    assert captured["fallbacks"] == "default"
    assert result.text == "Answer [1]" and result.input_tokens == 100 and not result.refused


def test_haiku_skips_fallbacks(monkeypatch):
    llm = AnthropicLLM("claude-haiku-5-5", api_key="test-key")
    captured = {}
    monkeypatch.setattr(llm.client.messages, "create", lambda **kw: captured.update(kw) or fake_response())
    llm.complete("s", "q")
    assert "fallbacks" not in captured


def test_refusal_is_flagged(monkeypatch):
    llm = AnthropicLLM("claude-opus-5-5", api_key="test-key")
    monkeypatch.setattr(llm.client.beta.messages, "create", lambda **kw: fake_response("", "refusal"))
    assert llm.complete("s", "q").refused


def test_slack_format_lists_sources():
    a = Answer("q", "Submit by quarter end [1].", True, [Citation(1, "Expenses", "https://x/expenses/")])
    out = format_for_slack(a)
    assert "*Sources*" in out and "<https://x/expenses/|Expenses>" in out


def test_ollama_request_shape(monkeypatch):
    llm = OllamaLLM("qwen2.5:7b")
    captured = {}

    def fake_post(path, json):
        captured.update(path=path, body=json)
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"message": {"content": " Answer [1] "}, "model": "qwen2.5:7b", "prompt_eval_count": 50, "eval_count": 5},
        )

    monkeypatch.setattr(llm.client, "post", fake_post)
    result = llm.complete("sys", "q")
    assert captured["path"] == "/api/chat" and captured["body"]["stream"] is False
    assert captured["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert result.text == "Answer [1]" and result.input_tokens == 50
