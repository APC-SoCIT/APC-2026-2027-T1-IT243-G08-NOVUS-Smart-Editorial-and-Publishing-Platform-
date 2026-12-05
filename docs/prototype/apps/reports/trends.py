"""Trends: each report's key figures week by week (month by month for a
year), so the Reports page shows which way things are moving, not only
how much happened.

Records are bucketed in Python, in Manila time, rather than with database
date functions: the volumes are small, and the result is the same on
SQLite and PostgreSQL.
"""
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db.models import Min
from django.utils import timezone

from apps.accounts.models import ReaderProfile
from apps.ai_eval.models import ArticleEvaluation
from apps.design.models import MagazineDesign
from apps.editorial.models import Article


class Buckets:
    """Consecutive weeks (Monday first) or calendar months covering a period."""

    def __init__(self, since, until, days):
        self.monthly = days > 120
        first, last = timezone.localdate(since), timezone.localdate(until)
        starts = []
        d = (first.replace(day=1) if self.monthly
             else first - timedelta(days=first.weekday()))
        while d <= last:
            starts.append(d)
            d = (date(d.year + d.month // 12, d.month % 12 + 1, 1) if self.monthly
                 else d + timedelta(days=7))
        self.starts = starts

    @property
    def unit(self):
        return "month" if self.monthly else "week"

    @property
    def labels(self):
        fmt = "%b %Y" if self.monthly else "%b %d"
        return [s.strftime(fmt) for s in self.starts]

    def index(self, moment):
        if moment is None:
            return None
        d = timezone.localdate(moment) if isinstance(moment, datetime) else moment
        key = d.replace(day=1) if self.monthly else d - timedelta(days=d.weekday())
        try:
            return self.starts.index(key)
        except ValueError:
            return None

    def count(self, moments):
        out = [0] * len(self.starts)
        for m in moments:
            i = self.index(m)
            if i is not None:
                out[i] += 1
        return out

    def total(self, pairs):
        """Sum of values per bucket, from (moment, value) pairs."""
        out = [0] * len(self.starts)
        for m, v in pairs:
            i = self.index(m)
            if i is not None:
                out[i] += v or 0
        return out


def _rate(part, whole):
    return [round(p / w * 100, 1) if w else None for p, w in zip(part, whole)]


def evaluation_trend(since, until, days):
    b = Buckets(since, until, days)
    qs = ArticleEvaluation.objects.filter(created_at__gte=since, created_at__lt=until)
    total = b.count(qs.values_list("created_at", flat=True))
    passed = b.count(qs.filter(overall_score__gte=settings.AI_PASSING_SCORE)
                     .values_list("created_at", flat=True))
    return {"unit": b.unit, "labels": b.labels,
            "evaluations": total, "pass_rate": _rate(passed, total)}


def pipeline_trend(since, until, days):
    b = Buckets(since, until, days)
    started = b.count(Article.objects.filter(created_at__gte=since, created_at__lt=until)
                      .values_list("created_at", flat=True))
    published = b.count(Article.objects.filter(
        status=Article.Status.PUBLISHED, published_at__gte=since, published_at__lt=until)
        .values_list("published_at", flat=True))

    # Deadlines missed: articles whose deadline fell in the bucket and that
    # were first submitted after it, or not at all while it has passed.
    today = timezone.localdate()
    due = (Article.objects.filter(deadline__gte=timezone.localdate(since),
                                  deadline__lte=min(timezone.localdate(until), today))
           .exclude(status__in=[Article.Status.OPEN, Article.Status.WITHDRAWN])
           .annotate(first_submitted=Min("versions__created_at"))
           .values_list("deadline", "first_submitted"))
    missed_dates = []
    for deadline, submitted in due:
        late = (timezone.localdate(submitted) > deadline) if submitted else deadline < today
        if late:
            missed_dates.append(deadline)
    return {"unit": b.unit, "labels": b.labels, "started": started,
            "published": published, "deadlines_missed": b.count(missed_dates)}


def production_trend(since, until, days):
    b = Buckets(since, until, days)
    designs = MagazineDesign.objects.filter(created_at__gte=since, created_at__lt=until)
    return {"unit": b.unit, "labels": b.labels,
            "submitted": b.count(designs.values_list("created_at", flat=True)),
            "approved": b.count(designs.filter(status=MagazineDesign.Status.APPROVED)
                                .values_list("created_at", flat=True))}


def revenue_trend(since, until, days):
    from apps.payments.models import Transaction

    b = Buckets(since, until, days)
    paid = Transaction.objects.filter(kind=Transaction.Kind.PAYMENT,
                                      status=Transaction.Status.SUCCEEDED,
                                      occurred_at__gte=since, occurred_at__lt=until)
    cents = b.total(paid.values_list("occurred_at", "amount_cents"))
    new_subs = b.count(ReaderProfile.objects.filter(
        tier=ReaderProfile.Tier.SUBSCRIBER,
        subscription_started_at__gte=since, subscription_started_at__lt=until)
        .values_list("subscription_started_at", flat=True))
    return {"unit": b.unit, "labels": b.labels,
            "revenue": [c / 100 for c in cents], "new_subscribers": new_subs}
