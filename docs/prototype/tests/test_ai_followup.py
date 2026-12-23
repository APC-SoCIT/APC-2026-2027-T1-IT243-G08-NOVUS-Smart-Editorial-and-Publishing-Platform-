"""Revision notes are followed up on resubmission, and facts are listed for a
person to verify. Neither changes the score or the outcome."""
import json

import pytest

from apps.ai_eval import services
from apps.ai_eval.followup import clean_facts, clean_note_checks, notes_to_check
from apps.editorial.models import Article, RevisionNote

from .test_ai_checks import make, reply, submit

BASE = {k: v for k, v in reply(60).items() if k not in ("raw_response", "ai_model")}


class Client:
    answers, sent = [], []

    def __init__(self, **kwargs):
        self.messages = self

    def create(self, **kwargs):
        Client.sent.append(kwargs["messages"][0]["content"])
        answer = {**BASE, **Client.answers.pop(0)}

        class Block:
            type, text = "text", json.dumps(answer)

        class Msg:
            content, usage, stop_reason = [Block()], None, "end_turn"
        return Msg()


@pytest.fixture
def model(settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "sk-ant-test"
    monkeypatch.setattr("apps.ai_eval.services.anthropic.Anthropic", Client)
    monkeypatch.setattr("apps.editorial.views.evaluate_article", services.evaluate_article)
    Client.sent = []

    def _set(*answers):
        Client.answers = list(answers)
    return _set


def revise(client, aid, words):
    a = Article.objects.get(pk=aid)
    # Move this round into the past, clear of the cooldown and after the others.
    n = a.evaluations.count()
    a.versions.filter(number=n).update(created_at=f"2026-0{n}-01T00:00:00Z")
    latest = a.evaluations.order_by("-id").first()
    a.evaluations.filter(pk=latest.pk).update(created_at=f"2026-0{n}-02T00:00:00Z")
    client.patch(f"/api/editorial/articles/{aid}/", {"body": a.body + f"<p>{words}</p>"}, format="json")


SUGGEST = [{"section": "Opening", "note_type": "STRUCTURE", "instruction": "Lead with the claim.",
            "priority": "HIGH"},
           {"section": "", "note_type": "FACTUAL", "instruction": "Name the source.", "priority": "LOW"}]


@pytest.mark.django_db
class TestFollowUp:
    def test_a_first_submission_has_nothing_to_follow_up(self, auth_client, writer, model):
        model({"follow_up": [{"note": 1, "status": "FIXED"}]})
        c = auth_client(writer)
        r = submit(c, make(c))
        assert r.data["note_checks"] == []
        assert "Notes from the last round" not in Client.sent[0]

    def test_each_note_is_answered_on_resubmission(self, auth_client, writer, model):
        model({"suggestions": SUGGEST},
              {"follow_up": [{"note": 2, "status": "fixed", "comment": "Source named."}]})
        c = auth_client(writer)
        aid = make(c)
        submit(c, aid)
        revise(c, aid, "More reporting here.")
        r = submit(c, aid)
        assert r.status_code == 201, r.data
        assert "Notes from the last round:\n1. " in Client.sent[1]
        by = {n["instruction"]: n for n in r.data["note_checks"]}
        assert by["Name the source."]["status"] in ("FIXED", "NOT_CHECKED")
        assert sorted(n["status"] for n in r.data["note_checks"]) == ["FIXED", "NOT_CHECKED"]
        # A follow-up never moves the score or the gate.
        assert r.data["overall_score"] == 60 and r.data["gate"] == "RETURNED"

    def test_an_unfixed_note_is_asked_about_again(self, auth_client, writer, model):
        model({"suggestions": SUGGEST[:1]},
              {"follow_up": [{"note": 1, "status": "NOT_FIXED", "comment": "Still buried."}]},
              {"follow_up": [{"note": 1, "status": "FIXED", "comment": "Now first."}]},
              {})
        c = auth_client(writer)
        aid = make(c)
        submit(c, aid)
        for n, expected in ((1, ["NOT_FIXED"]), (2, ["FIXED"]), (3, [])):
            if n > 1:  # only the unfinished follow-up keeps an old note alive
                RevisionNote.objects.filter(article_id=aid).update(created_at="2025-06-01T00:00:00Z")
            revise(c, aid, f"Round {n} of reporting.")
            r = submit(c, aid)
            assert [x["status"] for x in r.data["note_checks"]] == expected

    def test_editors_notes_come_first_and_the_list_is_capped(
            self, auth_client, writer, editor, model, settings):
        settings.AI_MAX_NOTE_CHECKS = 2
        model({"suggestions": SUGGEST})
        c = auth_client(writer)
        aid = make(c)
        submit(c, aid)
        a = Article.objects.get(pk=aid)
        RevisionNote.objects.create(article=a, editor=editor, instruction="Call the mayor.")
        a.versions.create(number=9, title="t", body="b", submitted_by=writer)
        notes = notes_to_check(a)
        assert len(notes) == 2 and notes[0].instruction == "Call the mayor."

    def test_the_editor_sees_both_lists(self, auth_client, writer, editor, model):
        model({"overall_score": 85, "facts": [{"text": "They was ready.", "kind": "quote", "check": "Ask."}]})
        c = auth_client(writer)
        aid = make(c)
        submit(c, aid)
        ev = auth_client(editor).get(f"/api/editorial/articles/{aid}/").json()["latest_evaluation"]
        assert ev["facts"] == [{"text": "They was ready.", "kind": "QUOTE", "check": "Ask."}]
        assert ev["note_checks"] == []


@pytest.mark.parametrize("raw", [None, "no", {"note": 1}, [1, "x", {"note": "one"}]])
def test_a_garbled_follow_up_never_reads_as_fixed(raw):
    note = RevisionNote(pk=5, instruction="Fix it.")
    assert [c["status"] for c in clean_note_checks(raw, [note])] == ["NOT_CHECKED"]


def test_only_facts_that_are_in_the_article_are_listed(settings):
    a = Article(title="Ports", excerpt="Since 1998.",
                body="<p>Mayor <b>Ana Cruz</b> said it cost ₱4&nbsp;million. “We’re proud,” she said.</p>")
    raw = [{"text": "Mayor Ana Cruz", "kind": "NAME", "check": "Spelling."},
           {"text": "mayor ana cruz", "kind": "NAME"},
           {"text": "₱4 million", "kind": "FIGURE"},
           {"text": "\"We're proud,\"", "kind": "QUOTE"},
           {"text": "Since 1998", "kind": "DATE"},
           {"text": "₱9 billion", "kind": "FIGURE"},
           {"text": "said it", "kind": "ODD"}, "junk"]
    assert [(f["text"], f["kind"]) for f in clean_facts(raw, a)] == [
        ("Mayor Ana Cruz", "NAME"), ("₱4 million", "FIGURE"), ("\"We're proud,\"", "QUOTE"),
        ("Since 1998", "DATE"), ("said it", "CLAIM")]
    settings.AI_MAX_FACTS = 2
    assert len(clean_facts(raw, a)) == 2
