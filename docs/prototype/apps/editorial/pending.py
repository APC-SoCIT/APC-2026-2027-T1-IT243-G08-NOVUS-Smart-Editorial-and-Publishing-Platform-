"""Panel comment 7: "What are the items with pending actions?"

One list per person of everything waiting on them, worked out from status
rather than stored, so it can never drift from the real state of the work.
Each item says what to do, on what, by when, and where to go to do it.
"""
from datetime import date

from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import staff_permission

from apps.design.models import MagazineDesign
from apps.issues.models import Issue

from .models import Article

S = Article.Status


def _article(a, action, link):
    return {
        "kind": "article", "id": a.id, "action": action, "title": a.title,
        "link": link, "due": a.deadline.isoformat() if a.deadline else None,
        "is_overdue": a.is_overdue,
    }


def _issue(i, action, link):
    due = i.target_release_date
    return {
        "kind": "issue", "id": i.id, "action": action,
        "title": f"Issue {i.number} — {i.title}", "link": link,
        "due": due.isoformat() if due else None,
        "is_overdue": bool(due and due < timezone.localdate()),
    }


def _writer_items(user):
    actions = {S.ASSIGNED: "Start writing", S.DRAFTING: "Finish and submit",
               S.REVISION_REQUESTED: "Revise and resubmit"}
    qs = Article.objects.filter(writer=user, status__in=list(actions))
    return [_article(a, actions[a.status], f"/compose/{a.id}") for a in qs]


def _editor_items(user):
    items = [_article(a, "Review submission", f"/editor/review/{a.id}")
             for a in Article.objects.filter(status=S.UNDER_REVIEW, returned_by_ai=False)]
    items += [_article(a, "Give to a writer", "/editor")
              for a in Article.objects.filter(status=S.OPEN)]
    items += [_article(a, "Place in an issue", "/editor")
              for a in Article.objects.filter(status=S.APPROVED, issue__isnull=True)]
    items += [_issue(d.issue, f"{'Approve layout again' if d.recheck_reason else 'Review layout'} {d.version}", "/editor")
              for d in MagazineDesign.objects.filter(
                  status=MagazineDesign.Status.PENDING_REVIEW).select_related("issue")]
    return items


def _publisher_items(user):
    items = [_article(a, "Sign off", f"/editor/review/{a.id}")
             for a in Article.objects.filter(status=S.PENDING_SIGNOFF).exclude(writer=user)]
    unpublished = Issue.objects.exclude(
        status__in=[Issue.Status.PUBLISHED, Issue.Status.ARCHIVED, Issue.Status.SCHEDULED])
    items += [_issue(i, "Publish issue", f"/publisher/issue/{i.id}")
              for i in unpublished if i.is_ready]
    return items


def _designer_items(user):
    D = MagazineDesign.Status
    items = [_issue(d.issue, f"Revise layout {d.version}", "/designer")
             for d in MagazineDesign.objects.filter(
                 designer=user, status=D.REVISION_REQUESTED).select_related("issue")]
    # A closed issue with no layout in review or approved is waiting for one.
    laid_out = MagazineDesign.objects.filter(
        status__in=[D.PENDING_REVIEW, D.APPROVED, D.REVISION_REQUESTED]).values("issue_id")
    items += [_issue(i, "Lay out issue", "/designer")
              for i in Issue.objects.filter(status=Issue.Status.COMPILED)
              .exclude(id__in=laid_out)]
    return items


BY_ROLE = {
    "WRITER": [_writer_items],
    # An editor may write too; their own drafts are pending on them as well.
    "EDITOR": [_editor_items, _writer_items],
    "PUBLISHER": [_publisher_items],
    "GRAPHIC_DESIGNER": [_designer_items],
    # The administrator holds every role's authority.
    "ADMIN": [_editor_items, _publisher_items],
}


def pending_actions(user):
    """Everything waiting on this user: overdue first, then soonest due,
    then items with no date."""
    items = []
    for build in BY_ROLE.get(user.role, []):
        items += build(user)
    items.sort(key=lambda i: (not i["is_overdue"], i["due"] is None,
                              i["due"] or date.max.isoformat(), i["title"].lower()))
    return {"count": len(items),
            "overdue": sum(1 for i in items if i["is_overdue"]),
            "items": items}


class PendingActionsView(APIView):
    """GET editorial/pending-actions/: everything waiting on the signed-in
    staff member."""

    def get_permissions(self):
        return [staff_permission()]

    def get(self, request):
        return Response(pending_actions(request.user))
