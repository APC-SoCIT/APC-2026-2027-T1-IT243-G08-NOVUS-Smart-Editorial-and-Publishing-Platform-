"""Which assessment describes the copy as it stands.

Every submission stores a version first and its assessment after. When the
assessment fails, the newest version has none, and the previous score belongs
to older copy. Showing it would tell an editor the new copy had been checked.
"""


def assessment_missing(article):
    """True when the latest submission was never assessed."""
    version = article.versions.order_by("-created_at").first()
    if version is None:
        return False
    latest = article.evaluations.order_by("-created_at").first()
    return latest is None or latest.created_at < version.created_at


def current_evaluation(article):
    """The assessment of the latest submission, or None."""
    latest = article.evaluations.order_by("-created_at").first()
    return None if latest is None or assessment_missing(article) else latest
