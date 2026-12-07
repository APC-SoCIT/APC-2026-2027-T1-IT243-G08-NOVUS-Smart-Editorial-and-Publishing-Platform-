"""The publisher's review of an editor's article is a full cycle (sign off
or send back with notes), and no article moves on without a category."""
import pytest

from apps.editorial.models import Article
from apps.issues.models import Issue
from apps.notifications.models import Notification

from .test_editorial_flow import draft_payload

S = Article.Status
URL = "/api/editorial/articles/"
NOTE = {"notes": [{"section": "Intro", "note_type": "STRUCTURE",
                   "instruction": "Open with the numbers.", "priority": "HIGH"}]}


def editor_submits(client, **extra):
    d = client.post(URL, draft_payload("Editor piece", **extra))
    r = client.post(f"{URL}{d.data['id']}/submit/", {"ai_use": "NONE"}, format="json")
    return r, Article.objects.get(pk=d.data["id"])


@pytest.mark.django_db
class TestPublisherReviewCycle:
    def test_publisher_sends_it_back_and_the_editor_resubmits(self, auth_client, editor, publisher):
        ed = auth_client(editor)
        _, a = editor_submits(ed)
        assert a.status == S.PENDING_SIGNOFF
        r = auth_client(publisher).post(f"{URL}{a.id}/request-revision/", NOTE, format="json")
        assert r.status_code == 200
        a.refresh_from_db()
        assert a.status == S.REVISION_REQUESTED and a.revision_notes.count() == 1
        n = Notification.objects.filter(recipient=editor, kind=Notification.Kind.REVISION).get()
        assert n.link == f"/compose/{a.id}"
        # The editor revises and resubmits: it goes back to the publisher.
        from datetime import timedelta
        from django.utils import timezone
        a.evaluations.update(created_at=timezone.now() - timedelta(minutes=10))
        ed = auth_client(editor)
        ed.patch(f"{URL}{a.id}/", {"body": a.body + "<p>The numbers come first now, as asked.</p>"})
        r = ed.post(f"{URL}{a.id}/submit/", {"ai_use": "NONE"}, format="json")
        a.refresh_from_db()
        assert a.status == S.PENDING_SIGNOFF, r.json()

    def test_each_reviewer_acts_only_on_their_stage(self, auth_client, editor, publisher, writer):
        _, mine = editor_submits(auth_client(editor))
        theirs = Article.objects.create(writer=writer, title="Writer piece", body="<p>x</p>",
                                        status=S.UNDER_REVIEW, category="Tech")
        assert auth_client(editor).post(f"{URL}{mine.id}/request-revision/", NOTE,
                                        format="json").status_code == 403
        assert auth_client(publisher).post(f"{URL}{theirs.id}/request-revision/", NOTE,
                                           format="json").status_code == 403

    def test_nothing_to_send_back_once_approved(self, auth_client, editor, writer):
        a = Article.objects.create(writer=writer, title="Done", body="<p>x</p>",
                                   status=S.APPROVED, category="Tech")
        assert auth_client(editor).post(f"{URL}{a.id}/request-revision/", NOTE,
                                        format="json").status_code == 409


@pytest.mark.django_db
class TestCategoryRequired:
    def test_cannot_submit_without_one(self, auth_client, writer):
        c = auth_client(writer)
        d = c.post(URL, draft_payload("No section", category=""))
        r = c.post(f"{URL}{d.data['id']}/submit/", {"ai_use": "NONE"}, format="json")
        assert r.status_code == 400
        assert any("category" in reason for reason in r.json()["reasons"])

    def test_cannot_assign_without_one(self, auth_client, editor, writer):
        r = auth_client(editor).post(f"{URL}assign/", {"title": "Ports", "writer": writer.pk},
                                     format="json")
        assert r.status_code == 400 and "category" in r.json()

    def test_review_can_fill_it_in_before_approving(self, auth_client, editor, writer):
        a = Article.objects.create(writer=writer, title="Legacy", body="<p>x</p>",
                                   status=S.UNDER_REVIEW)
        ed = auth_client(editor)
        r = ed.post(f"{URL}{a.id}/approve/")
        assert r.status_code == 409 and r.json()["code"] == "no_category"
        assert ed.post(f"{URL}{a.id}/set-category/", {"category": "life"},
                       format="json").json()["category"] == "Life"
        assert ed.post(f"{URL}{a.id}/approve/").status_code == 200

    def test_sign_off_needs_one_too(self, auth_client, editor, publisher):
        a = Article.objects.create(writer=editor, title="Legacy", body="<p>x</p>",
                                   status=S.PENDING_SIGNOFF)
        assert auth_client(publisher).post(f"{URL}{a.id}/sign-off/").status_code == 409

    def test_an_issue_with_an_uncategorised_article_is_not_ready(self, publisher, writer):
        issue = Issue.objects.create(number=90, title="Test", created_by=publisher)
        Article.objects.create(writer=writer, title="Old", body="<p>x</p>",
                               status=S.APPROVED, issue=issue)
        assert any("no category" in r for r in issue.blocking_reasons())
        assert issue.is_ready is False
