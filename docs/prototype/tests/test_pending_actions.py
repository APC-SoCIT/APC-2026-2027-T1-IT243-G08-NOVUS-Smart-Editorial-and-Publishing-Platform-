"""Panel comment 7: each staff member gets one list of what is waiting on
them, worked out from status, overdue first."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.design.models import MagazineDesign
from apps.editorial.models import Article
from apps.issues.models import Issue

URL = "/api/editorial/pending-actions/"
S = Article.Status
today = timezone.localdate


def art(writer, title, status, **kw):
    return Article.objects.create(writer=writer, title=title, body="<p>x</p>", status=status, **kw)


def actions(client):
    data = client.get(URL).json()
    return data, [(i["action"], i["title"]) for i in data["items"]]


@pytest.mark.django_db
class TestPendingActions:
    def test_writer_sees_their_own_work_overdue_first(self, auth_client, writer, make_user):
        other = make_user("w2@boss.ph", User.Role.WRITER)
        art(writer, "Later", S.DRAFTING, deadline=today() + timedelta(days=5))
        art(writer, "Late", S.ASSIGNED, deadline=today() - timedelta(days=1))
        art(writer, "Sent back", S.REVISION_REQUESTED)
        art(writer, "With editor", S.UNDER_REVIEW)
        art(other, "Not mine", S.ASSIGNED)
        data, got = actions(auth_client(writer))
        assert got == [("Start writing", "Late"), ("Finish and submit", "Later"),
                       ("Revise and resubmit", "Sent back")]
        assert data["count"] == 3 and data["overdue"] == 1
        assert data["items"][0]["link"].startswith("/compose/")

    def test_editor_sees_reviews_backlog_and_placing(self, auth_client, editor, writer):
        art(writer, "Submitted", S.UNDER_REVIEW)
        art(writer, "Returned by the gate", S.UNDER_REVIEW, returned_by_ai=True)
        Article.objects.create(title="Backlog idea", body="", status=S.OPEN, assigned_by=editor)
        art(writer, "Approved, no issue", S.APPROVED)
        _, got = actions(auth_client(editor))
        assert set(got) == {("Review submission", "Submitted"), ("Give to a writer", "Backlog idea"),
                            ("Place in an issue", "Approved, no issue")}

    def test_editor_sees_layouts_to_review(self, auth_client, editor, publisher, make_user):
        issue = Issue.objects.create(number=70, title="Leaders", created_by=publisher)
        MagazineDesign.objects.create(issue=issue, version="v1.0",
                                      designer=make_user("d@boss.ph", User.Role.GRAPHIC_DESIGNER))
        _, got = actions(auth_client(editor))
        assert ("Review layout v1.0", "Issue 70 — Leaders") in got

    def test_publisher_sees_signoffs_but_not_their_own(self, auth_client, publisher, editor):
        art(editor, "Editor's own piece", S.PENDING_SIGNOFF)
        _, got = actions(auth_client(publisher))
        assert got == [("Sign off", "Editor's own piece")]

    def test_designer_sees_closed_issues_without_a_layout_and_revisions(
            self, auth_client, publisher, make_user):
        designer = make_user("d@boss.ph", User.Role.GRAPHIC_DESIGNER)
        needs = Issue.objects.create(number=71, title="Needs layout", created_by=publisher,
                                     status=Issue.Status.COMPILED)
        Issue.objects.create(number=72, title="Still planning", created_by=publisher)
        sent_back = Issue.objects.create(number=73, title="Sent back", created_by=publisher,
                                         status=Issue.Status.COMPILED)
        MagazineDesign.objects.create(issue=sent_back, version="v1.0", designer=designer,
                                      status=MagazineDesign.Status.REVISION_REQUESTED)
        _, got = actions(auth_client(designer))
        assert set(got) == {("Lay out issue", f"Issue 71 — {needs.title}"),
                            ("Revise layout v1.0", "Issue 73 — Sent back")}

    def test_readers_are_refused(self, auth_client, make_user):
        reader = make_user("r@boss.ph", User.Role.READER)
        assert auth_client(reader).get(URL).status_code == 403
