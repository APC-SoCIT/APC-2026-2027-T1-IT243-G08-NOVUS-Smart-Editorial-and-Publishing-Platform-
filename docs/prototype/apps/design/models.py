from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel
from apps.common.storage import private_storage


class MagazineDesign(TimeStampedModel):
    """
    UC-1.12 Upload Magazine Design / UC-1.15 Resubmit Magazine Design.

    One row per *version*. A resubmission never overwrites its predecessor —
    `version` is unique per design line, so the review history survives.

    Phase 1 stores files on local media. The container diagram specifies
    Cloudflare R2 for production; swapping is a storage-backend change in
    settings and does not touch this model.
    """

    class Status(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Pending Editor Review"
        APPROVED = "APPROVED", "Approved"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision Requested"
        SUPERSEDED = "SUPERSEDED", "Superseded"

    issue = models.ForeignKey(
        "issues.Issue", on_delete=models.CASCADE, related_name="designs",
    )
    version = models.CharField(max_length=20, default="v1.0")
    # The layout is the product subscribers pay for, so it lives in a
    # private bucket and is reachable only through a signed URL issued
    # after an entitlement check (UC-8.1).
    file = models.FileField(upload_to="designs/%Y/%m/",
                            storage=private_storage)

    designer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="magazine_designs",
    )
    notes_to_editor = models.TextField(blank=True)

    # The newsstand thumbnail readers see in the issue archive. Supplied by
    # the Designer with the layout; the Publisher may replace it.
    cover_image = models.ImageField(upload_to="covers/%Y/%m/", null=True, blank=True)

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING_REVIEW
    )

    # UC-1.13 / UC-1.14: the Editor's verdict on this version.
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="design_reviews",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    revision_notes = models.TextField(blank=True)

    # Set when an approved layout goes back to the editor because the issue's
    # articles changed after it was approved. Cleared by the next decision.
    recheck_reason = models.CharField(max_length=400, blank=True)

    file_size = models.PositiveBigIntegerField(
        default=0,
        help_text="Bytes, recorded at upload so storage can be reported "
                  "without listing the bucket.",
    )
    file_purged = models.BooleanField(
        default=False,
        help_text="The object has been removed from storage. The record is "
                  "retained because the review history is metadata, not the "
                  "file itself.",
    )
    purged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "version"],
                name="unique_design_version_per_issue",
            )
        ]

    def __str__(self):
        return f"{self.issue} {self.version} ({self.status})"
