from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.common.permissions import role_permission, staff_permission
from apps.notifications.models import Notification
from apps.publishing.services import NotReady, publish_issue

from .models import Issue
from .serializers import (
    IssueDetailSerializer,
    IssueListSerializer,
    ScheduleSerializer,
)


class IssueViewSet(viewsets.ModelViewSet):
    """
    Module 2: Manage Publication.

    The Publisher creates and releases issues (UC-2.1, UC-2.4, UC-2.5, UC-2.7).
    Editors and other staff read them, since assignment (UC-1.11) and layout
    (UC-1.12) both need to know which issues are open.
    """

    queryset = Issue.objects.prefetch_related("articles", "designs").select_related("created_by")
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        return IssueListSerializer if self.action == "list" else IssueDetailSerializer

    def get_permissions(self):
        if self.action in ("create", "partial_update", "schedule",
                           "publish", "archive", "close", "reopen",
                           "unschedule", "order", "archive_older"):
            return [role_permission("PUBLISHER")()]
        # Issues being planned are staff business; readers see published
        # ones through apps.content.
        return [staff_permission()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def partial_update(self, request, *args, **kwargs):
        """A published issue is a record of what was released, so its number
        and title no longer change."""
        issue = self.get_object()
        if issue.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED):
            return Response(
                {"detail": f"Issue #{issue.number} has been published. "
                           f"Its details can no longer be changed."},
                status=status.HTTP_409_CONFLICT)
        return super().partial_update(request, *args, **kwargs)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """UC-2.2 Compile Issue — close the table of contents.

        Once closed, no further articles may be assigned. This is what lets a
        designer lay out pages knowing the contents will not change under
        them, and what stops a late assignment quietly invalidating a
        publisher's plan.
        """
        issue = self.get_object()

        if issue.is_closed:
            return Response({"detail": "This issue is already closed."},
                            status=status.HTTP_409_CONFLICT)

        if issue.total_articles == 0:
            return Response(
                {"detail": "An issue with no articles cannot be closed."},
                status=status.HTTP_409_CONFLICT)

        issue.status = Issue.Status.COMPILED
        issue.closed_at = timezone.now()
        issue.closed_by = request.user
        issue.reopen_reason = ""
        issue.save(update_fields=["status", "closed_at", "closed_by",
                                  "reopen_reason", "updated_at"])

        from apps.accounts.models import User
        from apps.notifications.services import notify_many
        notify_many(
            User.objects.filter(role__in=[User.Role.EDITOR,
                                          User.Role.GRAPHIC_DESIGNER],
                                is_active=True),
            Notification.Kind.SUBMITTED,
            f"Issue #{issue.number} is closed. Its contents are now fixed.",
            f"/issues-overview",
        )
        return Response(IssueDetailSerializer(issue).data)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        """Reopen a closed issue, with a reason.

        Late-breaking stories are real, and a lock with no override is one
        people route around — by publishing standalone, or by asking an
        administrator to edit the database. Recording the reason keeps the
        decision visible instead.
        """
        issue = self.get_object()

        if issue.status == Issue.Status.SCHEDULED:
            return Response(
                {"detail": "This issue is scheduled. Cancel its release "
                           "first, then reopen it."},
                status=status.HTTP_409_CONFLICT)

        if issue.status != Issue.Status.COMPILED:
            return Response(
                {"detail": f"Only a closed issue can be reopened "
                           f"(this one is {issue.get_status_display().lower()})."},
                status=status.HTTP_409_CONFLICT)

        reason = (request.data.get("reason") or "").strip()
        if len(reason) < 5:
            return Response({"detail": "Give a reason for reopening."},
                            status=status.HTTP_400_BAD_REQUEST)

        issue.status = Issue.Status.PLANNING
        issue.reopen_reason = reason
        issue.closed_at = None
        issue.save(update_fields=["status", "reopen_reason", "closed_at",
                                  "updated_at"])
        return Response(IssueDetailSerializer(issue).data)

    @action(detail=True, methods=["post"])
    def schedule(self, request, pk=None):
        """UC-2.4 Schedule Issue Release. Scheduling again moves the time (A1).

        Only a closed issue can be given a time: otherwise its articles could
        still change between now and a release nobody is watching."""
        issue = self.get_object()
        if issue.status == Issue.Status.PLANNING:
            return Response(
                {"detail": "Close this issue first. Its articles must be "
                           "fixed before a release is scheduled."},
                status=status.HTTP_409_CONFLICT)
        if issue.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED):
            return Response(
                {"detail": "This issue has already been published."},
                status=status.HTTP_409_CONFLICT)
        if not issue.is_ready:
            return Response(
                {"detail": "Issue is not ready.", "reasons": issue.blocking_reasons()},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = ScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        issue.scheduled_for = serializer.validated_data["scheduled_for"]
        issue.scheduled_by = request.user
        issue.status = Issue.Status.SCHEDULED
        issue.save(update_fields=["scheduled_for", "scheduled_by", "status", "updated_at"])
        return Response(IssueDetailSerializer(issue).data)

    @action(detail=True, methods=["post"])
    def unschedule(self, request, pk=None):
        """Cancel a scheduled release. The issue stays closed."""
        issue = self.get_object()
        if issue.status != Issue.Status.SCHEDULED:
            return Response({"detail": "This issue is not scheduled."},
                            status=status.HTTP_409_CONFLICT)
        issue.unschedule()
        return Response(IssueDetailSerializer(issue).data)

    @action(detail=True, methods=["post"])
    def order(self, request, pk=None):
        """Set the order readers see the articles in. Takes every article id
        in the issue, first to last."""
        issue = self.get_object()
        if issue.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED):
            return Response(
                {"detail": "This issue has been published. Its order is settled."},
                status=status.HTTP_409_CONFLICT)
        ids = request.data.get("articles")
        held = set(issue.articles.values_list("id", flat=True))
        if (not isinstance(ids, list) or not all(isinstance(i, int) for i in ids)
                or len(ids) != len(held) or set(ids) != held):
            # Another person added or removed one while this list was open.
            return Response(
                {"detail": "The articles in this issue have changed. "
                           "Reload the page and try again."},
                status=status.HTTP_409_CONFLICT)
        with transaction.atomic():
            for n, article_id in enumerate(ids, start=1):
                issue.articles.filter(pk=article_id).update(issue_order=n)
        return Response(IssueDetailSerializer(self.get_object()).data)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """UC-2.5 Execute Live Publishing."""
        issue = self.get_object()
        try:
            publish_issue(issue, request.user)
        except NotReady as exc:
            return Response(
                {"detail": "Issue is not ready to publish.", "reasons": exc.reasons},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(IssueDetailSerializer(issue).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        """UC-2.7 Archive Previous Issue."""
        issue = self.get_object()
        if issue.status != Issue.Status.PUBLISHED:
            return Response(
                {"detail": "Only a published issue can be archived."},
                status=status.HTTP_409_CONFLICT,
            )
        if issue == Issue.current():
            return Response(
                {"detail": f"Issue #{issue.number} is the current issue. It can "
                           f"be archived once a newer one is published."},
                status=status.HTTP_409_CONFLICT,
            )
        issue.status = Issue.Status.ARCHIVED
        issue.save(update_fields=["status", "updated_at"])
        return Response(IssueDetailSerializer(issue).data)

    @action(detail=False, methods=["post"], url_path="archive-older")
    def archive_older(self, request):
        """UC-2.7 A1 Bulk Archive: every published issue but the current one."""
        current = Issue.current()
        older = Issue.objects.filter(status=Issue.Status.PUBLISHED)
        if current:
            older = older.exclude(pk=current.pk)
        numbers = sorted(older.values_list("number", flat=True))
        older.update(status=Issue.Status.ARCHIVED, updated_at=timezone.now())
        return Response({"archived": numbers})
