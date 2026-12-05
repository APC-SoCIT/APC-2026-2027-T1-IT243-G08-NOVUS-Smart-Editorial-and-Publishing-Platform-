"""Reports: each figure comes with the previous period, categories are
reported, and the whole set downloads as one Excel workbook."""
from datetime import timedelta
from io import BytesIO

import pytest
from django.utils import timezone
from openpyxl import load_workbook

from apps.ai_eval.models import ArticleEvaluation
from apps.editorial.models import Article

S = Article.Status


def art(writer, title, status, days_ago=1, **kw):
    a = Article.objects.create(writer=writer, title=title, body="<p>x</p>", status=status, **kw)
    Article.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
    return a


@pytest.mark.django_db
class TestPipelineReport:
    def test_this_period_against_the_one_before(self, auth_client, editor, writer):
        now = timezone.now()
        art(writer, "New", S.DRAFTING, days_ago=5, category="Tech")
        art(writer, "Out now", S.PUBLISHED, days_ago=10, category="Tech",
            published_at=now - timedelta(days=2))
        art(writer, "Older", S.PUBLISHED, days_ago=45, category="Life",
            published_at=now - timedelta(days=40))
        d = auth_client(editor).get("/api/reports/pipeline/?days=30").json()
        assert (d["total"], d["published"]) == (2, 1)
        assert (d["previous"]["total"], d["previous"]["published"]) == (1, 1)

    def test_categories_with_average_ai_score(self, auth_client, editor, writer):
        a = art(writer, "Chips", S.UNDER_REVIEW, category="Tech")
        art(writer, "Coffee", S.DRAFTING, category="Life")
        for score in (80, 70):
            ArticleEvaluation.objects.create(article=a, grammar_score=score, readability_score=score,
                                             overall_score=score, recommendation="APPROVE")
        cats = {c["category"]: c for c in
                auth_client(editor).get("/api/reports/pipeline/").json()["categories"]}
        assert cats["Tech"]["articles"] == 1 and cats["Tech"]["avg_score"] == 75.0
        assert cats["Life"]["avg_score"] is None

    def test_a_bad_window_falls_back(self, auth_client, editor):
        assert auth_client(editor).get("/api/reports/pipeline/?days=abc").json()["window_days"] == 90


@pytest.mark.django_db
class TestEvaluationReport:
    def test_a_perfect_score_is_in_the_top_band(self, auth_client, editor, writer):
        a = art(writer, "Clean", S.UNDER_REVIEW)
        ArticleEvaluation.objects.create(article=a, grammar_score=100, readability_score=100,
                                         overall_score=100, recommendation="APPROVE")
        d = auth_client(editor).get("/api/reports/evaluation/").json()
        assert d["distribution"][-1] == {"band": "90-100", "count": 1}
        assert "previous" in d and d["previous"]["total_evaluations"] == 0


@pytest.mark.django_db
class TestExport:
    def get_book(self, client):
        r = client.get("/api/reports/export/?days=30")
        assert r.status_code == 200
        assert r["Content-Disposition"].endswith('.xlsx"')
        return load_workbook(BytesIO(r.content))

    def test_the_publisher_gets_every_report(self, auth_client, publisher, writer):
        art(writer, "Chips", S.DRAFTING, category="Tech")
        wb = self.get_book(auth_client(publisher))
        assert wb.sheetnames == ["AI evaluation", "Editorial pipeline", "Production", "Subscriptions"]
        values = [c for row in wb["Editorial pipeline"].iter_rows(values_only=True) for c in row]
        assert "By category" in values and "Tech" in values

    def test_an_editor_gets_no_revenue(self, auth_client, editor):
        assert "Subscriptions" not in self.get_book(auth_client(editor)).sheetnames

    def test_writers_cannot_export(self, auth_client, writer):
        assert auth_client(writer).get("/api/reports/export/").status_code == 403


@pytest.mark.django_db
class TestTrends:
    def test_weekly_buckets_cover_the_period(self, auth_client, editor, writer):
        now = timezone.now()
        art(writer, "This week", S.PUBLISHED, days_ago=3, published_at=now - timedelta(days=1))
        t = auth_client(editor).get("/api/reports/pipeline/?days=30").json()["trend"]
        assert t["unit"] == "week" and 5 <= len(t["labels"]) <= 6
        assert sum(t["published"]) == 1 and t["published"][-1] + t["published"][-2] == 1
        assert len(t["started"]) == len(t["labels"])

    def test_a_year_is_monthly(self, auth_client, editor):
        t = auth_client(editor).get("/api/reports/evaluation/?days=365").json()["trend"]
        assert t["unit"] == "month" and len(t["labels"]) in (12, 13)

    def test_pass_rate_per_week(self, auth_client, editor, writer):
        a = art(writer, "Scored", S.UNDER_REVIEW)
        for score in (90, 50):
            ArticleEvaluation.objects.create(article=a, grammar_score=score, readability_score=score,
                                             overall_score=score, recommendation="APPROVE")
        t = auth_client(editor).get("/api/reports/evaluation/?days=30").json()["trend"]
        i = max(range(len(t["evaluations"])), key=lambda k: t["evaluations"][k])
        assert t["evaluations"][i] == 2 and t["pass_rate"][i] == 50.0

    def test_a_late_first_submission_is_a_missed_deadline(self, auth_client, editor, writer):
        from apps.editorial.models import ArticleVersion
        a = art(writer, "Late", S.UNDER_REVIEW, days_ago=20,
                deadline=timezone.localdate() - timedelta(days=10))
        v = ArticleVersion.objects.create(article=a, number=1, title=a.title, body=a.body,
                                          submitted_by=writer)
        ArticleVersion.objects.filter(pk=v.pk).update(created_at=timezone.now() - timedelta(days=5))
        art(writer, "Never submitted", S.DRAFTING, days_ago=20,
            deadline=timezone.localdate() - timedelta(days=10))
        art(writer, "Due later", S.DRAFTING, days_ago=2,
            deadline=timezone.localdate() + timedelta(days=5))
        t = auth_client(editor).get("/api/reports/pipeline/?days=30").json()["trend"]
        assert sum(t["deadlines_missed"]) == 2
