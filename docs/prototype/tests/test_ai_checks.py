"""Errors the AI finds are never lost, quick fixes are decided before an
article moves on, and a failed assessment never shows an old score."""
import json

import anthropic
import httpx
import pytest

from apps.ai_eval import authorship, services
from apps.ai_eval.fixes import apply_fix, by_hand, clean_fixes
from apps.ai_eval.models import ArticleEvaluation
from apps.editorial.models import Article

from .test_editorial_flow import draft_payload

FIX = {"original": "They was ready.", "replacement": "They were ready.",
       "reason": "Agreement.", "note_type": "GRAMMAR"}
FIX2 = {"original": "She go home.", "replacement": "She goes home.",
        "reason": "Agreement.", "note_type": "GRAMMAR"}


def reply(score, fixes=()):
    return {"grammar_score": score, "readability_score": score, "overall_score": score,
            "recommendation": "APPROVE", "summary": "Fine.", "suggestions": [],
            "fixes": [{**f, "id": f"f{i + 1}"} for i, f in enumerate(fixes)],
            "raw_response": {}, "ai_model": "test"}


@pytest.fixture
def assess(monkeypatch):
    def _set(result):
        def fake(article):
            if isinstance(result, Exception):
                raise result
            return json.loads(json.dumps(result))
        monkeypatch.setattr("apps.editorial.views.evaluate_article", fake)
    return _set


def make(client, title="Ports"):
    p = draft_payload(title)
    p["body"] += "<p>They was ready. She go home.</p>"
    return client.post("/api/editorial/articles/", p, format="json").data["id"]


def submit(client, aid):
    return client.post(f"/api/editorial/articles/{aid}/submit/", {}, format="json")


# ---------------------------------------------------------------- what is sent

def test_paragraphs_reach_the_model_apart():
    text = services.article_text(Article(
        title="T", category="Business", excerpt="A line.",
        body="<p>First ends.</p><p>Second &amp; last.</p>"))
    assert "First ends.\n\nSecond & last." in text
    assert "Section: Business" in text and "Standfirst: A line." in text


# ---------------------------------------------------------------- matching

@pytest.mark.parametrize("body, original", [
    ("<p>We don’t knows.</p>", "We don't knows."),
    ("<p>We don't&nbsp;knows.</p>", "We don't knows."),
    ("<p>Salt &amp; pepper is here.</p>", "Salt & pepper is here."),
])
def test_a_fix_survives_quote_space_and_entity_differences(body, original):
    fixes = clean_fixes([{"original": original, "replacement": "Fixed.", "reason": ""}], body)
    assert len(fixes) == 1 and apply_fix(body, fixes[0]) == "<p>Fixed.</p>"


def test_curly_apostrophes_are_kept():
    fix = {"original": "We don't knows.", "replacement": "We don't know."}
    assert apply_fix("<p>We don’t knows.</p>", fix) == "<p>We don’t know.</p>"


def test_an_error_that_cannot_be_applied_becomes_a_note():
    body = "<p>It <b>are</b> late. He go. He go.</p>"
    raw = [{"original": "It are late.", "replacement": "It is late."},
           {"original": "He go.", "replacement": "He goes."},
           {"original": "Not in the text.", "replacement": "Invented."}]
    kept = clean_fixes(raw, body)
    assert kept == []
    notes = [n["instruction"] for n in by_hand(raw, kept, body)]
    assert notes == ["Change “It are late.” to “It is late.”.", "Change “He go.” to “He goes.”."]


# ---------------------------------------------------------------- the gate

@pytest.mark.django_db
class TestFixesAreDecided:
    def test_the_writer_must_decide_before_resubmitting(self, auth_client, writer, assess):
        assess(reply(60, [FIX, FIX2]))
        c = auth_client(writer)
        aid = make(c)
        assert submit(c, aid).data["gate"] == "RETURNED"
        r = submit(c, aid)
        assert r.status_code == 400
        assert any("2 quick fixes from the last assessment still need a decision" in x
                   for x in r.data["reasons"])

        assert c.post(f"/api/editorial/articles/{aid}/fixes/f1/dismiss/").status_code == 200
        r = c.post(f"/api/editorial/articles/{aid}/fixes/apply-all/")
        assert r.status_code == 200 and r.data["applied"] == 1
        body = Article.objects.get(pk=aid).body
        assert "She goes home." in body and "They was ready." in body

        assess(reply(90))
        assert submit(c, aid).data["gate"] == "PASSED"

    def test_an_error_fixed_by_hand_counts_as_decided(self, auth_client, writer, assess):
        assess(reply(60, [FIX]))
        c = auth_client(writer)
        aid = make(c)
        submit(c, aid)
        a = Article.objects.get(pk=aid)
        c.patch(f"/api/editorial/articles/{aid}/",
                {"body": a.body.replace("They was", "They were")}, format="json")
        assess(reply(90))
        assert submit(c, aid).status_code == 201

    def test_a_pass_keeps_its_fixes_and_the_editor_settles_them(
            self, auth_client, writer, editor, assess):
        assess(reply(88, [FIX]))
        c = auth_client(writer)
        aid = make(c)
        assert submit(c, aid).data["gate"] == "PASSED"
        # With the editor now, so no longer the writer's to change.
        assert c.post(f"/api/editorial/articles/{aid}/fixes/f1/apply/").status_code == 403

        c = auth_client(editor)
        r = c.post(f"/api/editorial/articles/{aid}/approve/")
        assert r.status_code == 409 and "1 quick fix still needs a decision" in r.data["detail"]
        r = c.post(f"/api/editorial/articles/{aid}/fixes/apply-all/")
        assert "They were ready." in r.data["body"]
        assert r.data["evaluation"]["accepted_history"][0]["by_writer"] is False
        assert c.post(f"/api/editorial/articles/{aid}/approve/").status_code == 200

    def test_the_publisher_settles_an_editors_article(
            self, auth_client, editor, publisher, make_user, assess):
        assess(reply(88, [FIX]))
        c = auth_client(editor)
        aid = make(c)
        submit(c, aid)
        assert c.post(f"/api/editorial/articles/{aid}/fixes/apply-all/").status_code == 403
        c = auth_client(publisher)
        assert c.post(f"/api/editorial/articles/{aid}/sign-off/").status_code == 409
        assert c.post(f"/api/editorial/articles/{aid}/fixes/f1/dismiss/").status_code == 200
        assert c.post(f"/api/editorial/articles/{aid}/sign-off/").status_code == 200


# ---------------------------------------------------------------- failures

@pytest.mark.django_db
def test_a_failed_reassessment_never_shows_the_old_score(auth_client, writer, editor, assess):
    assess(reply(60, [FIX]))
    c = auth_client(writer)
    aid = make(c)
    submit(c, aid)
    c.post(f"/api/editorial/articles/{aid}/fixes/apply-all/")
    assess(RuntimeError("service down"))
    assert submit(c, aid).data["gate"] == "BYPASSED"

    c = auth_client(editor)
    data = c.get(f"/api/editorial/articles/{aid}/").json()
    assert data["latest_evaluation"] is None and data["assessment_missing"] is True
    assert c.post(f"/api/editorial/articles/{aid}/approve/").status_code == 200


class FlakyClient:
    replies, calls = [], 0

    def __init__(self, **kwargs):
        self.messages = self

    def create(self, **kwargs):
        FlakyClient.calls += 1
        r = FlakyClient.replies.pop(0)
        if isinstance(r, Exception):
            raise r

        class Block:
            type, text = "text", r

        class Msg:
            content, usage, stop_reason = [Block()], None, "end_turn"
        return Msg()


GOOD = json.dumps({k: v for k, v in reply(80).items() if k not in ("raw_response", "ai_model")})


def overloaded():
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.InternalServerError("overloaded", response=httpx.Response(529, request=req), body=None)


@pytest.fixture
def flaky(settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", FlakyClient)
    FlakyClient.calls = 0

    def _set(*replies):
        FlakyClient.replies = list(replies)
        return Article(title="t", body="<p>b</p>")
    return _set


@pytest.mark.parametrize("first", [overloaded(), "sorry, I cannot", '{"grammar_score": 80'])
def test_a_quick_failure_is_tried_once_more(flaky, first):
    assert services.evaluate_article(flaky(first, GOOD))["overall_score"] == 80
    assert FlakyClient.calls == 2


def test_two_failures_give_up(flaky):
    with pytest.raises(services.EvaluationError):
        services.evaluate_article(flaky("no", "no", GOOD))
    assert FlakyClient.calls == 2


def test_no_retry_without_time_left(flaky, settings):
    settings.AI_TIMEOUT_SECONDS = 5
    with pytest.raises(services.EvaluationError):
        services.evaluate_article(flaky("no", GOOD))
    assert FlakyClient.calls == 1


def test_words_around_the_json_are_ignored(flaky):
    assert services.evaluate_article(flaky(f"Here it is:\n{GOOD}\nDone."))["overall_score"] == 80


# ---------------------------------------------------------------- Sapling

def test_a_long_article_is_sampled_start_middle_and_end():
    text = " ".join(f"Sentence number {i:04d} is here." for i in range(400))
    s = authorship.sample_text(text, 600)
    assert len(s) <= 600
    assert "number 0000" in s and "number 0399" in s
    assert any(f"number {i:04d}" in s for i in range(180, 220))
    assert authorship.sample_text("Short.", 600) == "Short."


@pytest.mark.django_db
def test_sapling_is_not_paid_for_a_returned_draft(auth_client, writer, assess, settings, monkeypatch):
    settings.SAPLING_API_KEY = "k" * 32
    monkeypatch.setattr("apps.ai_eval.authorship.httpx.post",
                        lambda *a, **k: pytest.fail("must not be called"))
    assess(reply(60))
    c = auth_client(writer)
    aid = make(c)
    submit(c, aid)
    assert Article.objects.get(pk=aid).ai_check == {}


@pytest.mark.django_db
def test_a_flagged_sentence_from_a_quick_fix_is_labelled(auth_client, writer, assess, settings, monkeypatch):
    settings.SAPLING_API_KEY = "k" * 32

    class R:
        def raise_for_status(self): pass

        def json(self):
            return {"score": .8, "sentence_scores": [
                {"sentence": "They were ready.", "score": .9}, {"sentence": "Other words here.", "score": .8}]}
    monkeypatch.setattr("apps.ai_eval.authorship.httpx.post", lambda *a, **k: R())
    c = auth_client(writer)
    aid = make(c)
    assess(reply(60, [FIX]))
    submit(c, aid)
    c.post(f"/api/editorial/articles/{aid}/fixes/apply-all/")
    assess(reply(90))
    submit(c, aid)
    top = Article.objects.get(pk=aid).ai_check["top_sentences"]
    assert [s["has_quick_fix"] for s in top] == [True, False]


@pytest.mark.django_db
def test_every_assessment_row_is_kept(auth_client, writer, assess):
    assess(reply(60))
    c = auth_client(writer)
    submit(c, make(c))
    assert ArticleEvaluation.objects.count() == 1
