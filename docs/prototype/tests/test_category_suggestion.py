"""Panel comments 2-4: the assign form suggests a category from the topic.
Only a category on the managed list ever comes back, and when the AI is off
or fails the editor simply picks one."""
import json

import pytest

from apps.accounts.models import User
from apps.editorial.models import Category

URL = "/api/editorial/categories/suggest/"


def fake_client(reply=None, error=None):
    class Client:
        sent = {}

        def __init__(self, **kwargs):
            Client.init = kwargs
            self.messages = self

        def create(self, **kwargs):
            Client.sent = kwargs
            if error:
                raise error

            class Block:
                type, text = "text", json.dumps(reply)

            class Msg:
                content = [Block()]
            return Msg()
    return Client


@pytest.fixture
def ai_on(settings):
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    settings.AI_SUGGEST_TIMEOUT_SECONDS = 8


@pytest.mark.django_db
class TestSuggestCategory:
    def test_suggests_a_category_from_the_list(self, auth_client, editor, ai_on, monkeypatch):
        client = fake_client({"category": "leadership", "reason": "About running a team."})
        monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", client)
        r = auth_client(editor).post(URL, {"topic": "Lessons from a carinderia owner",
                                           "brief": "How she leads 12 staff"}, format="json")
        assert r.status_code == 200
        assert r.json() == {"category": "Leadership", "reason": "About running a team.",
                            "available": True}
        # Only active categories are offered, with the short time limit.
        assert "- Business" in client.sent["messages"][0]["content"]
        assert client.init["timeout"] == 8 and client.init["max_retries"] == 0

    def test_a_name_not_on_the_list_is_no_suggestion(self, auth_client, editor, ai_on, monkeypatch):
        monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic",
                            fake_client({"category": "Food", "reason": "It is about food."}))
        r = auth_client(editor).post(URL, {"topic": "Best sisig in Pampanga"}, format="json")
        assert r.json() == {"category": "", "reason": "", "available": True}

    def test_archived_categories_are_not_offered(self, auth_client, editor, ai_on, monkeypatch):
        Category.objects.filter(name="Life").update(is_active=False)
        client = fake_client({"category": "Life", "reason": "Lifestyle."})
        monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", client)
        r = auth_client(editor).post(URL, {"topic": "Weekend markets"}, format="json")
        assert "- Life\n" not in client.sent["messages"][0]["content"] + "\n"
        assert r.json()["category"] == ""

    def test_a_failure_means_no_suggestion_not_an_error(self, auth_client, editor, ai_on, monkeypatch):
        monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic",
                            fake_client(error=TimeoutError("slow")))
        r = auth_client(editor).post(URL, {"topic": "Startup funding in 2027"}, format="json")
        assert r.status_code == 200 and r.json()["available"] is False

    def test_no_key_means_no_suggestion(self, auth_client, editor, settings):
        settings.ANTHROPIC_API_KEY = ""
        r = auth_client(editor).post(URL, {"topic": "Startup funding in 2027"}, format="json")
        assert r.status_code == 200 and r.json()["available"] is False

    def test_needs_a_topic(self, auth_client, editor):
        assert auth_client(editor).post(URL, {"topic": " a "}, format="json").status_code == 400

    def test_only_editors_may_ask(self, auth_client, writer, make_user):
        assert auth_client(writer).post(URL, {"topic": "Anything"}, format="json").status_code == 403
        reader = make_user("r@boss.ph", User.Role.READER)
        assert auth_client(reader).post(URL, {"topic": "Anything"}, format="json").status_code == 403
