"""
An approved layout is a PDF of particular articles. If one is added or taken
out afterwards, the PDF and the website no longer hold the same magazine, so
the approval cannot stand: the layout returns to the editor, who either
approves it again or asks the designer for a new version.
"""
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many


def contents_changed(issue, what):
    """Call after an article joins or leaves an issue. `what` is a sentence
    saying what changed, shown to everyone it affects. Does nothing when no
    layout has been approved yet."""
    from apps.accounts.models import User
    from apps.issues.models import Issue

    from .models import MagazineDesign

    if issue is None or issue.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED):
        return

    waiting = issue.layout_to_recheck
    if waiting:
        # Already with the editor; keep the reason current.
        waiting.recheck_reason = f"{waiting.recheck_reason} {what}"[:400]
        waiting.save(update_fields=["recheck_reason", "updated_at"])
        return

    design = issue.approved_design
    if design is None:
        return

    design.status = MagazineDesign.Status.PENDING_REVIEW
    design.recheck_reason = what[:400]
    design.save(update_fields=["status", "recheck_reason", "updated_at"])

    message = f"The layout for Issue #{issue.number} needs approving again. {what}"[:255]
    notify_many(User.objects.filter(role=User.Role.EDITOR, is_active=True),
                Notification.Kind.DESIGN_UPLOADED, message, "/editor")
    notify(design.designer, Notification.Kind.DESIGN_UPLOADED, message, "/designer")

    # Its release was promised on the strength of that approval.
    if issue.status == Issue.Status.SCHEDULED:
        issue.unschedule()
        notify_many(User.objects.filter(role=User.Role.PUBLISHER, is_active=True),
                    Notification.Kind.REVISION,
                    f"The release of Issue #{issue.number} was cancelled. {what}"[:255],
                    f"/publisher/issue/{issue.id}")
