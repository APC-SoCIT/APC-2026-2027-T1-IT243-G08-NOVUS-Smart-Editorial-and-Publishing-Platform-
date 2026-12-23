"""The evaluation instructions are sent as a cached system block, long enough
to be cached by Haiku 5.5 (512-token minimum), while the article itself stays
outside the cached prefix."""
import json

import pytest

from apps.editorial.models import Article


class CapturingClient:
    sent = {}

    def __init__(self, **kwargs):
        self.messages = self

    def create(self, **kwargs):
        CapturingClient.sent = kwargs

        class Usage:
            input_tokens, output_tokens = 120, 80
            cache_creation_input_tokens, cache_read_input_tokens = 0, 900

        class Block:
            text = json.dumps({"grammar_score": 90, "readability_score": 88, "overall_score": 89,
                               "recommendation": "APPROVE", "summary": "Clean.",
                               "suggestions": [], "fixes": []})

        class Msg:
            content, usage = [Block()], Usage()
        return Msg()


@pytest.mark.django_db
def test_instructions_are_a_cached_system_block(settings, monkeypatch):
    from apps.ai_eval import services
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", CapturingClient)
    result = services.evaluate_article(Article(title="A headline", body="<p>The body of the piece.</p>"))
    system = CapturingClient.sent["system"]
    assert isinstance(system, list) and system[-1]["cache_control"] == {"type": "ephemeral"}
    assert system[-1]["text"] == services.EVAL_SYSTEM_PROMPT
    # The article is not part of the cached prefix.
    assert "The body of the piece." not in system[-1]["text"]
    assert "The body of the piece." in CapturingClient.sent["messages"][0]["content"]
    # Well over Haiku 5.5's 512-token minimum (at most about 5 characters a token).
    assert len(services.EVAL_SYSTEM_PROMPT) / 5 > 512
    assert result["overall_score"] == 89


@pytest.mark.django_db
def test_the_answer_is_read_from_the_text_block_whatever_comes_first(settings, monkeypatch):
    """A reply that opens with a non-text block (thinking) still parses."""
    from apps.ai_eval import services

    class Thinking:
        type, text = "thinking", None

    class Text:
        type = "text"
        text = json.dumps({"grammar_score": 80, "readability_score": 80, "overall_score": 80,
                           "recommendation": "APPROVE", "summary": "Fine.",
                           "suggestions": [], "fixes": []})

    class Client(CapturingClient):
        def create(self, **kwargs):
            class Msg:
                content, usage, stop_reason = [Thinking(), Text()], None, "end_turn"
            return Msg()

    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", Client)
    assert services.evaluate_article(Article(title="t", body="<p>b</p>"))["overall_score"] == 80


@pytest.mark.django_db
def test_thinking_cannot_use_up_the_reply(settings, monkeypatch):
    """Haiku 5.5 thinks by default and it counts toward max_tokens, so the
    short category call turns it off and the assessment leaves room for it."""
    from apps.ai_eval import services
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", CapturingClient)
    services.evaluate_article(Article(title="t", body="<p>b</p>"))
    assert CapturingClient.sent["max_tokens"] >= 8000
    services.suggest_category("Carinderias", "", ["Life", "Business"])
    assert CapturingClient.sent["extra_body"] == {"thinking": {"type": "disabled"}}
