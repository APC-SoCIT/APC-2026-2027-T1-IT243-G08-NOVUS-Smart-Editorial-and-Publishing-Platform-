"""Module 2 end to end: close, lay out, schedule, release, archive."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.design.models import MagazineDesign
from apps.editorial.models import Article
from apps.issues.models import Issue
from apps.notifications.models import Notification
from apps.publishing.services import release_due_issues

pytestmark = pytest.mark.django_db
D = MagazineDesign.Status


@pytest.fixture
def designer(make_user):
    return make_user("designer@boss.ph", User.Role.GRAPHIC_DESIGNER)


@pytest.fixture
def make_article(writer):
    def _make(title="Copy", issue=None, status="APPROVED", **kw):
        return Article.objects.create(title=title, body="<p>Final.</p>", writer=writer,
                                      category="Life", status=status, issue=issue, **kw)
    return _make


@pytest.fixture
def make_issue(publisher, designer, make_article):
    def _make(number, status="COMPILED", layout=True, articles=2, **kw):
        issue = Issue.objects.create(number=number, title=f"Issue {number}",
                                     status=status, created_by=publisher, **kw)
        for n in range(articles):
            make_article(f"Story {number}.{n}", issue,
                         "PUBLISHED" if status in ("PUBLISHED", "ARCHIVED") else "APPROVED",
                         issue_order=n + 1)
        if layout:
            MagazineDesign.objects.create(issue=issue, designer=designer, version="v1.0",
                                          status=D.APPROVED, file="designs/x.pdf")
        return issue
    return _make


def url(issue, action=""):
    return f"/api/publication/issues/{issue.pk}/" + (f"{action}/" if action else "")


def soon(**kw):
    return (timezone.now() + timedelta(**(kw or {"days": 1}))).isoformat()


def overdue(issue):
    Issue.objects.filter(pk=issue.pk).update(
        status="SCHEDULED", scheduled_for=timezone.now() - timedelta(minutes=1))


# --- scheduling --------------------------------------------------------------

def test_only_a_closed_issue_can_be_scheduled(auth_client, publisher, make_issue):
    c = auth_client(publisher)
    still_open = make_issue(1, "PLANNING")
    r = c.post(url(still_open, "schedule"), {"scheduled_for": soon()})
    assert r.status_code == 409 and "Close" in r.data["detail"]
    closed = make_issue(2)
    assert c.post(url(closed, "schedule"), {"scheduled_for": soon()}).status_code == 200


def test_a_schedule_can_be_moved_and_cancelled(auth_client, publisher, make_issue):
    c, issue = auth_client(publisher), make_issue(1)
    c.post(url(issue, "schedule"), {"scheduled_for": soon(days=1)})
    first = Issue.objects.get(pk=issue.pk).scheduled_for
    c.post(url(issue, "schedule"), {"scheduled_for": soon(days=3)})
    assert Issue.objects.get(pk=issue.pk).scheduled_for > first
    assert c.post(url(issue, "reopen"), {"reason": "late story"}).status_code == 409
    assert c.post(url(issue, "unschedule")).status_code == 200
    issue.refresh_from_db()
    assert (issue.status, issue.scheduled_for) == ("COMPILED", None)
    assert c.post(url(issue, "reopen"), {"reason": "late story"}).status_code == 200


def test_the_past_is_refused(auth_client, publisher, make_issue):
    r = auth_client(publisher).post(url(make_issue(1), "schedule"),
                                    {"scheduled_for": soon(days=-1)})
    assert r.status_code == 400


def test_a_published_issue_cannot_be_scheduled_again(auth_client, publisher, make_issue):
    issue = make_issue(1, "PUBLISHED", published_at=timezone.now())
    r = auth_client(publisher).post(url(issue, "schedule"), {"scheduled_for": soon()})
    issue.refresh_from_db()
    assert r.status_code == 409 and issue.status == "PUBLISHED"


@pytest.mark.parametrize("action", ["schedule", "unschedule", "order"])
def test_only_the_publisher_plans_releases(auth_client, editor, make_issue, action):
    assert auth_client(editor).post(url(make_issue(1), action)).status_code == 403


# --- release -----------------------------------------------------------------

def test_a_due_issue_is_released_once(publisher, make_issue):
    issue = make_issue(1)
    overdue(issue)
    Issue.objects.filter(pk=issue.pk).update(scheduled_by=publisher)
    assert release_due_issues() == [1]
    assert release_due_issues() == []
    issue.refresh_from_db()
    assert issue.status == "PUBLISHED" and issue.published_by == publisher
    assert set(issue.articles.values_list("status", flat=True)) == {"PUBLISHED"}
    assert Notification.objects.filter(recipient=publisher,
                                       message__contains="on schedule").count() == 1


def test_an_issue_not_yet_due_waits(make_issue):
    issue = make_issue(1)
    Issue.objects.filter(pk=issue.pk).update(
        status="SCHEDULED", scheduled_for=timezone.now() + timedelta(minutes=5))
    assert release_due_issues() == []


def test_an_issue_that_stopped_being_ready_is_returned_with_a_reason(publisher, make_issue):
    bad, good = make_issue(1, layout=False), make_issue(2)
    overdue(bad), overdue(good)
    assert release_due_issues() == [2]
    bad.refresh_from_db()
    assert bad.status == "COMPILED" and bad.scheduled_for is None
    assert Notification.objects.filter(recipient=publisher,
                                       message__contains="was not released").exists()


def test_the_timer_needs_its_secret(settings, make_issue):
    overdue(make_issue(1))
    path = "/api/scheduler/release-issues/"
    settings.SCHEDULER_TOKEN = ""
    assert APIClient().post(path, HTTP_X_SCHEDULER_TOKEN="").status_code == 403
    settings.SCHEDULER_TOKEN = "tok"
    assert APIClient().post(path, HTTP_X_SCHEDULER_TOKEN="no").status_code == 403
    assert APIClient().post(path, HTTP_X_SCHEDULER_TOKEN="tok").data == {"released": [1]}


@pytest.mark.parametrize("path", ["/api/content/issues/", "/api/content/articles/"])
def test_a_visitor_sees_a_due_issue_without_the_timer(make_issue, path):
    issue = make_issue(1)
    overdue(issue)
    r = APIClient().get(path)
    assert r.status_code == 200 and r.data["count"] > 0
    issue.refresh_from_db()
    assert issue.status == "PUBLISHED"


# --- the layout must match its articles --------------------------------------

def test_adding_an_article_sends_the_layout_back(auth_client, editor, designer,
                                                 make_issue, make_article):
    issue = make_issue(1, "PLANNING")
    late = make_article("Late story")
    r = auth_client(editor).post(f"/api/editorial/articles/{late.pk}/assign-issue/",
                                 {"issue": issue.pk})
    assert r.status_code == 200
    d = issue.designs.get()
    assert d.status == D.PENDING_REVIEW and "Late story" in d.recheck_reason
    assert not issue.is_ready
    assert any("approved again" in x for x in issue.blocking_reasons())
    assert Notification.objects.filter(recipient=designer).exists()

    auth_client(editor).post(f"/api/design/designs/{d.pk}/approve/")
    d.refresh_from_db()
    assert d.status == D.APPROVED and d.recheck_reason == ""
    assert Issue.objects.get(pk=issue.pk).is_ready


@pytest.mark.parametrize("how", ["pull-back", "withdraw"])
def test_losing_an_article_cancels_the_scheduled_release(auth_client, publisher,
                                                         make_issue, how):
    issue = make_issue(1)
    c = auth_client(publisher)
    c.post(url(issue, "schedule"), {"scheduled_for": soon()})
    a = issue.articles.first()
    r = c.post(f"/api/editorial/articles/{a.pk}/{how}/", {"reason": "Facts need checking."})
    assert r.status_code == 200, r.data
    issue.refresh_from_db()
    assert issue.status == "COMPILED" and issue.scheduled_for is None
    assert issue.designs.get().status == D.PENDING_REVIEW
    assert c.post(url(issue, "publish")).status_code == 409


def test_no_layout_yet_means_nothing_to_send_back(auth_client, editor, make_issue, make_article):
    issue = make_issue(1, "PLANNING", layout=False)
    r = auth_client(editor).post(
        f"/api/editorial/articles/{make_article().pk}/assign-issue/", {"issue": issue.pk})
    assert r.status_code == 200 and not issue.designs.exists()


def test_a_new_version_may_replace_a_layout_sent_back(auth_client, designer, make_issue,
                                                      monkeypatch):
    monkeypatch.setattr("apps.design.uploads.presign_put", lambda *a: "https://up")
    monkeypatch.setattr("apps.design.uploads.confirm", lambda *a, **k: 10)
    issue = make_issue(1)
    c, slot = auth_client(designer), "/api/design/uploads/presign/"
    new = {"issue": issue.pk, "version": "v2.0", "content_type": "application/pdf"}
    issue.designs.update(status=D.PENDING_REVIEW)
    assert c.post(slot, new).status_code == 409            # an ordinary first review
    issue.designs.update(recheck_reason="Changed.")
    key = c.post(slot, new).data["key"]
    assert c.post("/api/design/uploads/complete/", {**new, "key": key}).status_code == 201
    assert dict(issue.designs.values_list("version", "status")) == {
        "v1.0": D.SUPERSEDED, "v2.0": D.PENDING_REVIEW}


def test_a_closed_issue_keeps_its_articles(auth_client, editor, make_issue):
    issue = make_issue(1)
    a = issue.articles.first()
    r = auth_client(editor).post(f"/api/editorial/articles/{a.pk}/assign-issue/", {"issue": ""})
    a.refresh_from_db()
    assert r.status_code == 409 and a.issue == issue


def test_a_layout_cannot_be_approved_after_publication(auth_client, editor, designer, make_issue):
    issue = make_issue(1, "PUBLISHED")
    late = MagazineDesign.objects.create(issue=issue, designer=designer, version="v2.0",
                                         file="designs/y.pdf")
    assert auth_client(editor).post(f"/api/design/designs/{late.pk}/approve/").status_code == 409
    assert issue.approved_design.version == "v1.0"


# --- order -------------------------------------------------------------------

def test_the_publisher_sets_the_order_readers_see(auth_client, publisher, make_issue):
    issue = make_issue(1, articles=3)
    ids = list(issue.articles.order_by("issue_order").values_list("id", flat=True))
    wanted = [ids[2], ids[0], ids[1]]
    c = auth_client(publisher)
    r = c.post(url(issue, "order"), {"articles": wanted}, format="json")
    assert [a["id"] for a in r.data["articles"]] == wanted
    c.post(url(issue, "publish"))
    seen = APIClient().get(f"/api/content/issues/{issue.pk}/").data["articles"]
    assert [a["id"] for a in seen] == wanted
    assert c.post(url(issue, "order"), {"articles": ids}, format="json").status_code == 409


@pytest.mark.parametrize("change", [lambda i: i[:1], lambda i: i + [999], lambda i: [i[0], i[0]],
                                    lambda i: "no", lambda i: [str(x) for x in i]])
def test_an_order_must_hold_exactly_the_issue(auth_client, publisher, make_issue, change):
    issue = make_issue(1)
    ids = list(issue.articles.values_list("id", flat=True))
    r = auth_client(publisher).post(url(issue, "order"), {"articles": change(ids)}, format="json")
    assert r.status_code == 409


def test_a_new_article_goes_last(auth_client, editor, make_issue, make_article):
    issue = make_issue(1, "PLANNING")
    a = make_article()
    auth_client(editor).post(f"/api/editorial/articles/{a.pk}/assign-issue/", {"issue": issue.pk})
    a.refresh_from_db()
    assert a.issue_order == 3


# --- archive and record ------------------------------------------------------

def test_the_current_issue_cannot_be_archived(auth_client, publisher, make_issue):
    now = timezone.now()
    old = make_issue(1, "PUBLISHED", published_at=now - timedelta(days=30))
    new = make_issue(2, "PUBLISHED", published_at=now)
    c = auth_client(publisher)
    assert c.get(url(new)).data["is_current"] and not c.get(url(old)).data["is_current"]
    assert c.post(url(new, "archive")).status_code == 409
    assert c.post(url(old, "archive")).status_code == 200


def test_older_issues_are_archived_together(auth_client, publisher, editor, make_issue):
    now = timezone.now()
    for n in (1, 2, 3):
        make_issue(n, "PUBLISHED", published_at=now - timedelta(days=30 * (3 - n)))
    path = "/api/publication/issues/archive-older/"
    assert auth_client(editor).post(path).status_code == 403
    assert auth_client(publisher).post(path).data == {"archived": [1, 2]}
    assert Issue.objects.get(number=3).status == "PUBLISHED"


def test_a_published_issue_keeps_its_details(auth_client, publisher, make_issue):
    issue = make_issue(1, "PUBLISHED")
    r = auth_client(publisher).patch(url(issue), {"title": "Changed", "number": 9})
    issue.refresh_from_db()
    assert r.status_code == 409 and (issue.number, issue.title) == (1, "Issue 1")


# --- finished text stays finished --------------------------------------------

@pytest.mark.parametrize("state", ["UNDER_REVIEW", "PENDING_SIGNOFF", "APPROVED",
                                   "PUBLISHED", "WITHDRAWN"])
def test_text_cannot_change_once_writing_is_over(auth_client, writer, editor, make_article, state):
    a = make_article(status=state)
    path = f"/api/editorial/articles/{a.pk}/"
    for who in (writer, editor):
        assert auth_client(who).patch(path, {"body": "<p>New.</p>"}).status_code == 409
    a.refresh_from_db()
    assert a.body == "<p>Final.</p>"
    # Photography stays the editor's to correct, and only the editor's.
    assert auth_client(editor).patch(path, {"hero_caption": "Better"}).status_code == 200
    assert auth_client(writer).patch(path, {"hero_caption": "Mine"}).status_code == 409


@pytest.mark.parametrize("state", ["ASSIGNED", "DRAFTING", "REVISION_REQUESTED"])
def test_a_writer_still_edits_a_draft(auth_client, writer, make_article, state):
    a = make_article(status=state)
    r = auth_client(writer).patch(f"/api/editorial/articles/{a.pk}/", {"body": "<p>New.</p>"})
    assert r.status_code == 200
