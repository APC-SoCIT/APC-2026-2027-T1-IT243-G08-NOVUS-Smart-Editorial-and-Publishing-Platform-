import logging

"""
UC-2.5 Execute Live Publishing.

Two paths, both owned by the Publisher:

* publish_issue  — the magazine. Every assigned article goes live together,
  or none does.
* publish_article — a standalone web piece between issues. Only permitted for
  an approved article that is NOT assigned to an issue; an article bound to an
  issue must wait for that issue, or it would appear before the magazine it
  belongs to.
"""
from django.db import transaction
from django.utils import timezone

from apps.editorial.models import Article

logger = logging.getLogger(__name__)


class NotReady(Exception):
    """Raised when a publication target fails its readiness check. Carries the
    reasons so the Publisher sees what to chase (UC-2.5 E1)."""

    def __init__(self, reasons):
        self.reasons = reasons if isinstance(reasons, list) else [reasons]
        super().__init__("; ".join(self.reasons))


def subscribers():
    """Readers with a current subscription whose account can still sign in."""
    from django.db.models import Q
    from apps.accounts.models import ReaderProfile, User
    return (User.objects
            .filter(role=User.Role.READER, is_active=True, is_suspended=False,
                    reader_profile__tier=ReaderProfile.Tier.SUBSCRIBER)
            .filter(Q(reader_profile__subscription_renews_at__isnull=True)
                    | Q(reader_profile__subscription_renews_at__gt=timezone.now()))
            .select_related("notification_preference"))


@transaction.atomic
def publish_issue(issue, publisher):
    """Publishes the issue and all its articles atomically — a partial failure
    must never leave articles visible under an unpublished issue (UC-2.5 E2)."""
    from apps.issues.models import Issue

    # Locked and read again: the scheduled release and a publisher pressing
    # Publish can arrive together, and readers must hear about it once.
    issue.status = (Issue.objects.select_for_update()
                    .values_list("status", flat=True).get(pk=issue.pk))

    if issue.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED):
        raise NotReady([f"Issue is already {issue.get_status_display().lower()}."])

    # UC-2.2: an issue goes to press closed. Publishing one whose contents
    # could still change is precisely what closing prevents, so leaving the
    # step optional would make the lock ceremony rather than a control.
    if issue.status == Issue.Status.PLANNING:
        raise NotReady([
            "This issue has not been closed. Close it to fix the table of "
            "contents, then publish."
        ])

    # The layout is the edition. An issue without one has nothing to
    # publish, so it gates release rather than only the download.
    if not issue.approved_design:
        raise NotReady([
            "This issue has no approved layout. The designer must submit the "
            "edition and an editor must approve it before the issue can be "
            "published."
        ])

    if not issue.is_ready:
        raise NotReady(issue.blocking_reasons())

    now = timezone.now()
    issue.articles.update(status=Article.Status.PUBLISHED, published_at=now)

    issue.status = Issue.Status.PUBLISHED
    issue.published_at = now
    issue.published_by = publisher
    issue.scheduled_for = None
    issue.save(update_fields=["status", "published_at", "published_by",
                              "scheduled_for", "updated_at"])

    from apps.notifications.models import Notification
    from apps.notifications.services import notify_many
    notify_many([a.writer for a in issue.articles.all()],
                Notification.Kind.PUBLISHED,
                f"{issue} is now live.", "/read")
    # UC-2.5 step 3: subscribers are told the new issue is out. Those who
    # turned on email get it in their inbox once the release has committed.
    notify_many(subscribers(), Notification.Kind.NEW_ISSUE,
                f"{issue} is out. Read it now.", f"/issues/{issue.pk}")
    from apps.design.retention import purge_superseded_editions
    try:
        purge_superseded_editions(issue)
    except Exception:
        logger.exception("Retention sweep failed for issue %s", issue.number)

    return issue


def release_due_issues():
    """UC-2.4: publish every scheduled issue whose time has come.

    Safe to call as often as anyone likes: with nothing due it is one small
    query. An issue that is no longer ready goes back to closed and its
    publisher is told why, rather than being tried again for ever.

    Returns the numbers released.
    """
    from apps.accounts.models import User
    from apps.issues.models import Issue
    from apps.notifications.models import Notification
    from apps.notifications.services import notify_many

    due = list(Issue.objects.filter(status=Issue.Status.SCHEDULED,
                                    scheduled_for__lte=timezone.now())
               .order_by("scheduled_for").values_list("pk", flat=True))
    released = []
    for pk in due:
        try:
            with transaction.atomic():
                issue = (Issue.objects.select_for_update()
                         .filter(pk=pk, status=Issue.Status.SCHEDULED,
                                 scheduled_for__lte=timezone.now()).first())
                if issue is None:       # someone else got to it first
                    continue
                publishers = User.objects.filter(role=User.Role.PUBLISHER, is_active=True)
                link = f"/publisher/issue/{issue.pk}"
                try:
                    publish_issue(issue, issue.scheduled_by)
                except NotReady as exc:
                    issue.unschedule()
                    notify_many(publishers, Notification.Kind.REVISION,
                                (f"Issue #{issue.number} was not released as "
                                 f"scheduled. {exc.reasons[0]}")[:255], link)
                    continue
                notify_many(publishers, Notification.Kind.PUBLISHED,
                            f"Issue #{issue.number} was released on schedule.", link)
                released.append(issue.number)
        except Exception:
            # One failing issue must not hold back the others, or break the
            # page that prompted the check. It stays scheduled and is retried.
            logger.exception("Scheduled release failed for issue id %s", pk)
    return released


@transaction.atomic
def publish_article(article, publisher):
    """Publishes a standalone approved article not bound to an issue."""
    # An article in an issue is released with the issue, never on its own.
    # Publishing each one individually would put the issue live without its
    # approved layout, which is the check publish_issue exists to enforce.
    if article.issue_id:
        raise NotReady([
            f"This article belongs to Issue #{article.issue.number} and is "
            f"released with it. Publish the issue instead."
        ])

    if article.status != Article.Status.APPROVED:
        raise NotReady([
            f"Article must be approved before publishing "
            f"(currently {article.get_status_display()})."
        ])

    if article.issue_id is not None:
        raise NotReady([
            f"This article is assigned to Issue #{article.issue.number} and "
            f"publishes with that issue. Unassign it to publish separately."
        ])

    if not (article.category or "").strip():
        raise NotReady(["Give this article a category before publishing it."])

    article.status = Article.Status.PUBLISHED
    article.published_at = timezone.now()
    article.save(update_fields=["status", "published_at", "updated_at"])

    from apps.notifications.models import Notification
    from apps.notifications.services import notify
    notify(article.writer, Notification.Kind.PUBLISHED,
           f'"{article.title}" is now live.', f"/read/{article.id}")
    return article
