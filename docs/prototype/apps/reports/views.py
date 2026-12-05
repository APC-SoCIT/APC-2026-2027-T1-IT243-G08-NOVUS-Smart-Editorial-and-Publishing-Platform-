"""
Module 3: Manage Reports.

Every figure here is aggregated from records the pipeline already produces —
no reporting tables, no duplication. That keeps reports honest: they cannot
drift from the data they describe.
"""
from datetime import timedelta

from django.db.models import Avg, Count, Q
from django.utils import timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import ReaderProfile, User
from apps.ai_eval.models import ArticleEvaluation
from apps.design.models import MagazineDesign
from apps.editorial.models import Article
from apps.issues.models import Issue

from . import trends


class IsStaffRole(permissions.BasePermission):
    message = "Reports are available to editorial staff."

    def has_permission(self, request, view):
        u = request.user
        # The Reports page belongs to editors and publishers; a writer or a
        # designer has no business with every colleague's figures.
        return bool(u and u.is_authenticated and not getattr(u, "is_suspended", False)
                    and (u.role in (User.Role.EDITOR, User.Role.PUBLISHER, User.Role.ADMIN)
                         or u.is_superuser))


def _days(request, default_days=90):
    try:
        days = int(request.query_params.get("days", default_days))
    except (TypeError, ValueError):
        days = default_days
    return max(1, min(days, 365))


def _periods(days):
    """This period and the one just before it, of the same length, so every
    figure can be read against the last one: (since, until) pairs."""
    now = timezone.now()
    since = now - timedelta(days=days)
    return (since, now), (since - timedelta(days=days), since)


class PipelineReportView(APIView):
    """UC-3.2 Generate Editorial Pipeline Report.

    "In this period" figures count what happened in the window: articles
    started, published or withdrawn in it. "Right now" figures (overdue)
    describe the present, whatever the window.
    """

    permission_classes = [IsStaffRole]

    def get(self, request):
        days = _days(request)
        current, previous = _periods(days)
        return Response({
            "window_days": days,
            **pipeline_figures(*current),
            "previous": {k: v for k, v in pipeline_figures(*previous).items()
                         if k in PIPELINE_COMPARED},
            "overdue_now": Article.objects.filter(
                status__in=OPEN_STATUSES, deadline__lt=timezone.localdate()).count(),
            "categories": category_figures(*current),
            "trend": trends.pipeline_trend(*current, days),
            "writers": writer_figures(current[0]),
        })


OPEN_STATUSES = [Article.Status.ASSIGNED, Article.Status.DRAFTING,
                 Article.Status.REVISION_REQUESTED]
PIPELINE_COMPARED = ("total", "published", "withdrawn", "avg_turnaround_days")


def pipeline_figures(since, until):
    started = Article.objects.filter(created_at__gte=since, created_at__lt=until)
    published = Article.objects.filter(status=Article.Status.PUBLISHED,
                                       published_at__gte=since, published_at__lt=until)
    turnarounds = [(a.published_at - a.created_at).days
                   for a in published.only("created_at", "published_at")]
    return {
        "total": started.count(),
        "by_status": dict(started.values_list("status").annotate(n=Count("id"))
                          .values_list("status", "n")),
        "published": published.count(),
        "withdrawn": started.filter(status=Article.Status.WITHDRAWN).count(),
        "avg_turnaround_days": (round(sum(turnarounds) / len(turnarounds), 1)
                                if turnarounds else None),
    }


def category_figures(since, until):
    """Per category: articles started, published, and the average AI score
    of the assessments made in the period."""
    rows = {}
    started = (Article.objects.filter(created_at__gte=since, created_at__lt=until)
               .values("category").annotate(n=Count("id")))
    for r in started:
        rows.setdefault(r["category"] or "", {})["articles"] = r["n"]
    published = (Article.objects.filter(status=Article.Status.PUBLISHED,
                                        published_at__gte=since, published_at__lt=until)
                 .values("category").annotate(n=Count("id")))
    for r in published:
        rows.setdefault(r["category"] or "", {})["published"] = r["n"]
    scores = (ArticleEvaluation.objects.filter(created_at__gte=since, created_at__lt=until)
              .values("article__category").annotate(avg=Avg("overall_score")))
    for r in scores:
        rows.setdefault(r["article__category"] or "", {})["avg_score"] = round(r["avg"], 1)
    out = [{"category": name or "Uncategorised", "articles": v.get("articles", 0),
            "published": v.get("published", 0), "avg_score": v.get("avg_score")}
           for name, v in rows.items()]
    return sorted(out, key=lambda r: (-r["articles"], r["category"]))


def writer_figures(since):
    today = timezone.localdate()
    writers = list(
        User.objects.filter(role=User.Role.WRITER, is_active=True)
        .annotate(
            total=Count("written_articles",
                        filter=Q(written_articles__created_at__gte=since)),
            published=Count("written_articles",
                            filter=Q(written_articles__status=Article.Status.PUBLISHED,
                                     written_articles__published_at__gte=since)),
            open=Count("written_articles",
                       filter=Q(written_articles__status__in=OPEN_STATUSES)),
            overdue=Count("written_articles",
                          filter=Q(written_articles__status__in=OPEN_STATUSES,
                                   written_articles__deadline__lt=today)),
        )
        .values("id", "first_name", "last_name", "total", "published", "open", "overdue")
    )
    return sorted(writers, key=lambda w: -w["total"])


class EvaluationReportView(APIView):
    """UC-3.3 Generate AI Evaluation Summary.

    The measure that matters is the override rate: it tells the desk how often
    editorial judgement disagreed with the gate, which is the evidence for
    whether the threshold is set correctly.
    """

    permission_classes = [IsStaffRole]

    def get(self, request):
        days = _days(request)
        current, previous = _periods(days)
        figures = evaluation_figures(*current)
        before = evaluation_figures(*previous)
        return Response({
            "window_days": days,
            **figures,
            "previous": {"total_evaluations": before["total_evaluations"],
                         "pass_rate": before["pass_rate"],
                         "override_rate": before["override_rate"],
                         "avg_overall": before["averages"]["overall"]},
            "trend": trends.evaluation_trend(*current, days),
        })


def evaluation_figures(since, until):
    from django.conf import settings

    qs = ArticleEvaluation.objects.filter(created_at__gte=since, created_at__lt=until)
    total = qs.count()
    threshold = settings.AI_PASSING_SCORE

    passed = qs.filter(overall_score__gte=threshold).count()
    failed = total - passed
    overridden = qs.filter(is_overridden=True).count()

    # Ten-point score bands, so the shape of the distribution is visible.
    bands = []
    for low in range(0, 100, 10):
        high = 101 if low == 90 else low + 10   # 100 belongs in the top band
        bands.append({"band": f"{low}-{high - 1}",
                      "count": qs.filter(overall_score__gte=low,
                                         overall_score__lt=high).count()})

    averages = qs.aggregate(grammar=Avg("grammar_score"),
                            readability=Avg("readability_score"),
                            overall=Avg("overall_score"))

    # What the AI most often flags — the desk's recurring weakness.
    counts = {}
    for e in qs.only("suggestions"):
        for s in (e.suggestions or []):
            key = s.get("note_type", "OTHER")
            counts[key] = counts.get(key, 0) + 1
    common = sorted(({"note_type": k, "count": v} for k, v in counts.items()),
                    key=lambda x: -x["count"])

    return {
        "threshold": threshold,
        "total_evaluations": total,
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / total * 100, 1) if total else None,
        "overridden": overridden,
        "override_rate": round(overridden / failed * 100, 1) if failed else None,
        "averages": {k: round(v, 1) if v else None for k, v in averages.items()},
        "distribution": bands,
        "common_issues": common,
        "seeded_present": qs.filter(ai_model__in=["stub", "seed-demo"]).exists(),
    }


class CanSeeRevenue(permissions.BasePermission):
    """UC-3.1 E1: revenue figures are for the publisher and administrators."""
    message = "Revenue figures are for the publisher and administrators only."

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated
                    and u.role in (User.Role.PUBLISHER, User.Role.ADMIN))


class RevenueReportView(APIView):
    """UC-3.1 Generate Revenue Report: subscribers, and the payments PayRex
    confirmed in the period."""

    permission_classes = [CanSeeRevenue]

    def get(self, request):
        days = _days(request)
        (since, until), (prev_since, prev_until) = _periods(days)
        before = _revenue(prev_since, prev_until)

        return Response({
            "window_days": days,
            "trend": trends.revenue_trend(since, until, days),
            "previous": {
                "revenue_cents": before["revenue_cents"],
                "payments": before["payments"],
                "failed_payments": before["failed_payments"],
                "new_subscribers": ReaderProfile.objects.filter(
                    tier=ReaderProfile.Tier.SUBSCRIBER,
                    subscription_started_at__gte=prev_since,
                    subscription_started_at__lt=prev_until).count(),
            },
            "subscribers": ReaderProfile.objects.filter(
                tier=ReaderProfile.Tier.SUBSCRIBER).count(),
            "free_readers": ReaderProfile.objects.filter(
                tier=ReaderProfile.Tier.FREE).count(),
            "new_subscribers": ReaderProfile.objects.filter(
                tier=ReaderProfile.Tier.SUBSCRIBER,
                subscription_started_at__gte=since).count(),
            "premium_articles": Article.objects.filter(
                is_premium=True, status=Article.Status.PUBLISHED).count(),
            "issues_published": Issue.objects.filter(
                status=Issue.Status.PUBLISHED).count(),
            "issues_with_replica": sum(
                1 for i in Issue.objects.filter(status=Issue.Status.PUBLISHED)
                if i.approved_design
            ),
            **_revenue(since, until),
        })


def _revenue(since, until=None):
    """Payments PayRex confirmed in the window. Failed attempts are
    counted separately and add nothing to revenue."""
    from django.db.models import Count, Sum
    from apps.payments.models import Transaction

    window = Transaction.objects.filter(kind=Transaction.Kind.PAYMENT, occurred_at__gte=since)
    if until is not None:
        window = window.filter(occurred_at__lt=until)
    paid = window.filter(status=Transaction.Status.SUCCEEDED)
    by_plan = {row["plan"]: {"payments": row["n"], "revenue_cents": row["total"]}
               for row in paid.values("plan").annotate(n=Count("id"), total=Sum("amount_cents"))}
    return {
        "revenue_available": True,
        "revenue_cents": paid.aggregate(t=Sum("amount_cents"))["t"] or 0,
        "payments": paid.count(),
        "failed_payments": window.filter(status=Transaction.Status.FAILED).count(),
        "by_plan": by_plan,
        "note": "",
    }


class ProductionReportView(APIView):
    """Design and issue throughput — supports UC-3.2."""

    permission_classes = [IsStaffRole]

    def get(self, request):
        days = _days(request)
        current, previous = _periods(days)

        return Response({
            "window_days": days,
            **production_figures(*current),
            "previous": production_figures(*previous),
            "trend": trends.production_trend(*current, days),
            # Annotated under other names: "articles" is already the
            # relation, and reusing it raised an error on every request.
            "issues": [
                {"id": i["id"], "number": i["number"], "title": i["title"],
                 "status": i["status"], "articles": i["n_articles"], "approved": i["n_approved"]}
                for i in Issue.objects.annotate(
                    n_articles=Count("articles"),
                    n_approved=Count("articles",
                                     filter=Q(articles__status__in=[
                                         Article.Status.APPROVED,
                                         Article.Status.PUBLISHED])),
                ).values("id", "number", "title", "status", "n_articles", "n_approved")
                .order_by("-number")[:10]
            ],
        })


def production_figures(since, until):
    designs = MagazineDesign.objects.filter(created_at__gte=since, created_at__lt=until)
    return {
        "layouts_submitted": designs.count(),
        "layouts_approved": designs.filter(status=MagazineDesign.Status.APPROVED).count(),
        "layouts_revised": designs.filter(
            status=MagazineDesign.Status.REVISION_REQUESTED).count(),
        "superseded_versions": designs.filter(
            status=MagazineDesign.Status.SUPERSEDED).count(),
    }
