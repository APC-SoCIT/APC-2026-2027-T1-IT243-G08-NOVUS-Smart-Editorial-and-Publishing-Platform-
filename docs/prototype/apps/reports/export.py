"""Reports as one Excel workbook: every report the person may see, each on
its own sheet, with every table and the previous period beside each figure.

Built from the same figures as the Reports page, so the file always agrees
with what is on screen.
"""
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from rest_framework.views import APIView

from .views import (
    CanSeeRevenue, EvaluationReportView, IsStaffRole, PipelineReportView,
    ProductionReportView, RevenueReportView,
)

NAVY = "1A2744"
TITLE = Font(name="Arial", size=14, bold=True, color=NAVY)
HEAD = Font(name="Arial", size=10, bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor=NAVY)
BODY = Font(name="Arial", size=10)
BOLD = Font(name="Arial", size=10, bold=True)
NOTE = Font(name="Arial", size=9, italic=True, color="666666")


class Sheet:
    """Writes blocks down a sheet: a title, figure rows, then tables."""

    def __init__(self, wb, name, title, days):
        self.ws = wb.create_sheet(name)
        self.row = 1
        self.ws.cell(row=1, column=1, value=title).font = TITLE
        self.ws.cell(row=2, column=1,
                     value=f"Last {days} days, compared with the {days} days before. "
                           f"Generated {timezone.localtime():%Y-%m-%d %H:%M}.").font = NOTE
        self.row = 4
        self.widths = {}

    def _width(self, col, value):
        n = len(str(value)) if value is not None else 0
        self.widths[col] = max(self.widths.get(col, 8), min(n + 2, 60))

    def header(self, labels):
        for c, label in enumerate(labels, 1):
            cell = self.ws.cell(row=self.row, column=c, value=label)
            cell.font, cell.fill = HEAD, HEAD_FILL
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            self._width(c, label)
        self.row += 1

    def line(self, values, bold=False, formats=None):
        for c, v in enumerate(values, 1):
            cell = self.ws.cell(row=self.row, column=c, value=v)
            cell.font = BOLD if bold or c == 1 else BODY
            if formats and formats.get(c):
                cell.number_format = formats[c]
            self._width(c, v)
        self.row += 1

    def figures(self, rows):
        """rows: (label, value, previous or None, scope, number format)."""
        self.header(["Figure", "This period", "Previous period", "Change", "Scope"])
        for label, value, prev, scope, fmt in rows:
            r = self.row
            change = (f'=IF(OR(B{r}="",C{r}=""),"",B{r}-C{r})'
                      if prev is not None else None)
            self.line([label, value, prev, change, scope],
                      formats={2: fmt, 3: fmt, 4: fmt})
        self.gap()

    def table(self, title, labels, rows, formats=None):
        self.ws.cell(row=self.row, column=1, value=title).font = Font(
            name="Arial", size=11, bold=True, color=NAVY)
        self.row += 1
        self.header(labels)
        if not rows:
            self.line(["Nothing in this period."])
        for values in rows:
            self.line(values, formats=formats)
        self.gap()

    def gap(self):
        self.row += 1

    def finish(self):
        for col, w in self.widths.items():
            self.ws.column_dimensions[get_column_letter(col)].width = w
        self.ws.column_dimensions["A"].width = max(self.widths.get(1, 10), 28)
        self.ws.sheet_view.showGridLines = False


def _trend(sh, trend, columns):
    """columns: (heading, key, number format) for each series."""
    unit = trend["unit"]
    sh.table(f"Trend, {unit} by {unit}", [unit.capitalize() + " starting"] + [c[0] for c in columns],
             [[label] + [trend[c[1]][i] for c in columns] for i, label in enumerate(trend["labels"])],
             formats={i + 2: c[2] for i, c in enumerate(columns)})


def _label(s):
    return (s or "").replace("_", " ").capitalize()


def build_workbook(request):
    days = PipelineReportView().get(request).data["window_days"]
    wb = Workbook()
    wb.remove(wb.active)

    # ---- AI evaluation
    e = EvaluationReportView().get(request).data
    p = e["previous"]
    sh = Sheet(wb, "AI evaluation", "AI evaluation", days)
    pct = '0.0"%"'
    sh.figures([
        ("Evaluations", e["total_evaluations"], p["total_evaluations"], "In this period", "0"),
        ("Pass rate", e["pass_rate"], p["pass_rate"], "In this period", pct),
        ("Average overall score", e["averages"]["overall"], p["avg_overall"], "In this period", "0.0"),
        ("Override rate (of returned)", e["override_rate"], p["override_rate"], "In this period", pct),
        ("Average grammar score", e["averages"]["grammar"], None, "In this period", "0.0"),
        ("Average readability score", e["averages"]["readability"], None, "In this period", "0.0"),
        ("Passing mark", e["threshold"], None, "Setting", "0"),
    ])
    _trend(sh, e["trend"], [("Evaluations", "evaluations", "0"), ("Pass rate", "pass_rate", pct)])
    sh.table("Score distribution", ["Score band", "Evaluations"],
             [[b["band"], b["count"]] for b in e["distribution"]])
    sh.table("Most flagged", ["Issue type", "Times flagged"],
             [[_label(c["note_type"]), c["count"]] for c in e["common_issues"]])
    if e["seeded_present"]:
        sh.line(["Some evaluations in this period are demonstration data, not live AI output."])
    sh.finish()

    # ---- Editorial pipeline
    d = PipelineReportView().get(request).data
    p = d["previous"]
    sh = Sheet(wb, "Editorial pipeline", "Editorial pipeline", days)
    sh.figures([
        ("Articles started", d["total"], p["total"], "In this period", "0"),
        ("Articles published", d["published"], p["published"], "In this period", "0"),
        ("Articles withdrawn", d["withdrawn"], p["withdrawn"], "In this period", "0"),
        ("Average days, start to publication", d["avg_turnaround_days"],
         p["avg_turnaround_days"], "In this period", "0.0"),
        ("Overdue", d["overdue_now"], None, "Right now", "0"),
    ])
    _trend(sh, d["trend"], [("Started", "started", "0"), ("Published", "published", "0"),
                            ("Deadlines missed", "deadlines_missed", "0")])
    sh.table("Articles started in this period, by where they are now", ["Status", "Articles"],
             [[_label(k), v] for k, v in d["by_status"].items()])
    sh.table("By category", ["Category", "Articles started", "Published", "Average AI score"],
             [[c["category"], c["articles"], c["published"], c["avg_score"]]
              for c in d["categories"]], formats={4: "0.0"})
    sh.table("Writer output", ["Writer", "Started", "Published", "Open now", "Overdue now"],
             [[f'{w["first_name"]} {w["last_name"]}', w["total"], w["published"],
               w["open"], w["overdue"]] for w in d["writers"]])
    sh.finish()

    # ---- Production
    d = ProductionReportView().get(request).data
    p = d["previous"]
    sh = Sheet(wb, "Production", "Production", days)
    sh.figures([
        ("Layouts submitted", d["layouts_submitted"], p["layouts_submitted"], "In this period", "0"),
        ("Layouts approved", d["layouts_approved"], p["layouts_approved"], "In this period", "0"),
        ("Layouts sent back", d["layouts_revised"], p["layouts_revised"], "In this period", "0"),
        ("Superseded versions", d["superseded_versions"], p["superseded_versions"],
         "In this period", "0"),
    ])
    _trend(sh, d["trend"], [("Layouts submitted", "submitted", "0"), ("Approved", "approved", "0")])
    sh.table("Issue readiness (latest 10)", ["Issue", "Title", "Status", "Articles", "Approved"],
             [[f'#{i["number"]}', i["title"], _label(i["status"]), i["articles"], i["approved"]]
              for i in d["issues"]])
    sh.finish()

    # ---- Subscriptions, for those who may see revenue
    if CanSeeRevenue().has_permission(request, None):
        d = RevenueReportView().get(request).data
        p = d["previous"]
        sh = Sheet(wb, "Subscriptions", "Subscriptions and revenue", days)
        peso = '"₱"#,##0.00'
        sh.figures([
            ("Revenue", d["revenue_cents"] / 100, p["revenue_cents"] / 100, "In this period", peso),
            ("Payments", d["payments"], p["payments"], "In this period", "0"),
            ("Payments not completed", d["failed_payments"], p["failed_payments"],
             "In this period", "0"),
            ("New subscribers", d["new_subscribers"], p["new_subscribers"], "In this period", "0"),
            ("Subscribers", d["subscribers"], None, "Right now", "0"),
            ("Free readers", d["free_readers"], None, "Right now", "0"),
            ("Premium articles", d["premium_articles"], None, "Right now", "0"),
            ("Issues published", d["issues_published"], None, "Right now", "0"),
            ("Issues with a downloadable edition", d["issues_with_replica"], None, "Right now", "0"),
        ])
        _trend(sh, d["trend"], [("Revenue", "revenue", peso), ("New subscribers", "new_subscribers", "0")])
        sh.table("Revenue by plan", ["Plan", "Payments", "Revenue"],
                 [[_label(plan), v["payments"], (v["revenue_cents"] or 0) / 100]
                  for plan, v in d["by_plan"].items()], formats={3: peso})
        sh.finish()
    return wb, days


class ReportExportView(APIView):
    """GET reports/export/?days=90 → NOVUS-reports-<date>.xlsx"""

    permission_classes = [IsStaffRole]

    def get(self, request):
        wb, days = build_workbook(request)
        buf = BytesIO()
        wb.save(buf)
        name = f"NOVUS-reports-last-{days}-days-{timezone.localdate():%Y-%m-%d}.xlsx"
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response
