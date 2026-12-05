"""Panel comment 8: the writer declares how much AI helped, and an
AI-likelihood check runs on submission. Both are advisory: the score never
returns, blocks or rejects an article."""
import pytest

from apps.ai_eval import authorship
from apps.editorial.models import Article

from .test_editorial_flow import draft_payload


class FakeResponse:
    def __init__(self, data, code=200):
        self._data, self.status_code = data, code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def stub_sapling(monkeypatch, data=None, code=200, error=None):
    sent = {}

    def post(url, json=None, timeout=None):
        sent.update(url=url, json=json, timeout=timeout)
        if error:
            raise error
        return FakeResponse(data, code)
    monkeypatch.setattr("apps.ai_eval.authorship.httpx.post", post)
    return sent


SAPLING_REPLY = {
    "score": 0.83, "verdict": "ai", "low_confidence": False,
    "sentence_scores": [
        {"sentence": "In today's fast-paced world, logistics matter.", "score": 0.97},
        {"sentence": "Mang Ben has run the yard since 1998.", "score": 0.08},
        {"sentence": "It is important to note the many benefits.", "score": 0.91},
    ],
}


def submit(client, ai_use=None):
    draft = client.post("/api/editorial/articles/", draft_payload("Ports and people"))
    body = {"ai_use": ai_use} if ai_use is not None else {}
    r = client.post(f"/api/editorial/articles/{draft.data['id']}/submit/", body, format="json")
    return r, Article.objects.get(pk=draft.data["id"])


@pytest.mark.django_db
class TestSubmissionCheck:
    def test_declaration_and_likelihood_are_recorded(self, auth_client, writer, settings, monkeypatch):
        settings.SAPLING_API_KEY = "k" * 32
        settings.SAPLING_MAX_CHARS = 200
        sent = stub_sapling(monkeypatch, SAPLING_REPLY)
        r, article = submit(auth_client(writer), "none")
        assert r.status_code == 201
        assert article.ai_use_declared == "NONE"
        check = article.ai_check
        assert check["status"] == "CHECKED" and check["likelihood"] == 83
        assert check["partial"] is True and check["checked_chars"] <= 200
        # Highest first, only the ones the detector leans AI on.
        assert [s["score"] for s in check["top_sentences"]] == [97, 91]
        # Plain text, not HTML, and Sapling is asked not to keep the copy.
        assert "<p>" not in sent["json"]["text"] and sent["json"]["zero_retention"] is True

    def test_a_high_score_does_not_change_the_outcome(self, auth_client, writer, settings, monkeypatch):
        settings.SAPLING_API_KEY = "k" * 32
        stub_sapling(monkeypatch, {**SAPLING_REPLY, "score": 0.99})
        _, article = submit(auth_client(writer), "NONE")
        assert article.status == Article.Status.UNDER_REVIEW

    def test_detector_failure_is_recorded_as_unavailable(self, auth_client, writer, settings, monkeypatch):
        settings.SAPLING_API_KEY = "k" * 32
        stub_sapling(monkeypatch, {"code": "out_of_credits"}, code=402)
        r, article = submit(auth_client(writer), "ASSISTED")
        assert r.status_code == 201 and article.status == Article.Status.UNDER_REVIEW
        assert article.ai_check["status"] == "UNAVAILABLE"

    def test_no_key_means_no_call(self, auth_client, writer, monkeypatch):
        stub_sapling(monkeypatch, error=AssertionError("must not be called"))
        _, article = submit(auth_client(writer))
        assert article.ai_check["status"] == "UNAVAILABLE"
        assert article.ai_use_declared == ""

    def test_an_unknown_declaration_is_refused(self, auth_client, writer):
        r, article = submit(auth_client(writer), "maybe")
        assert r.status_code == 400 and article.status != Article.Status.UNDER_REVIEW

    def test_the_editor_sees_both(self, auth_client, writer, editor, settings, monkeypatch):
        settings.SAPLING_API_KEY = "k" * 32
        stub_sapling(monkeypatch, SAPLING_REPLY)
        _, article = submit(auth_client(writer), "GENERATED")
        data = auth_client(editor).get(f"/api/editorial/articles/{article.id}/").json()
        assert data["ai_use_declared"] == "GENERATED" and data["ai_check"]["likelihood"] == 83


def test_plain_text_keeps_paragraphs_and_decodes_entities():
    assert authorship.plain_text("<p>One &amp; two.</p><p>Three</p>") == "One & two.\nThree"


def test_clip_ends_on_a_sentence():
    text = "First sentence here. Second sentence is longer than the limit allows."
    assert authorship._clip(text, 30) == "First sentence here."
