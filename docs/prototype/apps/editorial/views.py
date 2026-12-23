import logging

from django.conf import settings
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from django.db import IntegrityError, transaction
from django.db.models import Max
from apps.ai_eval.current import current_evaluation
from apps.ai_eval.fixes import apply_fix, band_for, pending_fixes
from apps.ai_eval.models import FixDecision
from apps.ai_eval.models import ArticleEvaluation
from apps.ai_eval.serializers import ArticleEvaluationSerializer
from apps.ai_eval.services import evaluate_article
from apps.common.permissions import role_permission, staff_permission
from apps.design.recheck import contents_changed
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.publishing.services import NotReady, publish_article

from . import categories
from .models import Article, ArticleImage, ArticleVersion, Category, RevisionNote

logger = logging.getLogger(__name__)
from .serializers import (
    ArticleCreateSerializer,
    ArticleImageSerializer,
    AssignArticleSerializer,
    CategorySerializer,
    ArticleDetailSerializer,
    ArticleListSerializer,
    OverrideSerializer,
    RequestRevisionSerializer,
    WithdrawSerializer,
)



def notify_reviewers(article, message):
    """Whoever decides this article next. An editor's own copy goes to the
    publishers, since nobody signs off their own work."""
    User = type(article.writer)
    if article.status == Article.Status.PENDING_SIGNOFF:
        for p in User.objects.filter(role=User.Role.PUBLISHER, is_active=True):
            notify(p, Notification.Kind.SUBMITTED, message, "/publisher")
    elif article.editor or article.assigned_by:
        notify(article.editor or article.assigned_by, Notification.Kind.SUBMITTED,
               message, f"/editor/review/{article.id}")

def fixes_undecided(article, doing):
    """The refusal when quick fixes are still open, so an error the AI found
    is applied or knowingly dismissed before anyone passes the article."""
    left = len(pending_fixes(current_evaluation(article)))
    if not left:
        return None
    return Response(
        {"detail": f"{left} quick fix{'es' if left != 1 else ''} still need"
                   f"{'s' if left == 1 else ''} a decision. Apply or dismiss "
                   f"{'them' if left != 1 else 'it'} before {doing}."},
        status=status.HTTP_409_CONFLICT)


def needs_category(article, doing):
    """Nothing leaves review or reaches readers uncategorised. Returns the
    refusal, or None when the article has a category."""
    if (article.category or "").strip():
        return None
    return Response({"detail": f"Give this article a category before {doing}.",
                     "code": "no_category"}, status=status.HTTP_409_CONFLICT)


def compose_link(article):
    """Where the author edits: editors and writers have their own paths."""
    staff = article.writer.role in (article.writer.Role.EDITOR, article.writer.Role.ADMIN)
    return f"/compose/{article.id}" if staff else f"/writer/compose/{article.id}"


# An article is written in these stages and in no others. After that its text
# is what was reviewed, approved or published, and changes only by going back.
WRITABLE = (Article.Status.ASSIGNED, Article.Status.DRAFTING,
            Article.Status.REVISION_REQUESTED)
PHOTO_FIELDS = {"hero_image", "hero_caption"}


def edit_refusal(article, user, fields):
    """Why this person may not change these fields now, or None. Editors may
    still correct photography after the writing is done."""
    if article.status in WRITABLE:
        return None
    if user.role in (user.Role.EDITOR, user.Role.ADMIN) and set(fields) <= PHOTO_FIELDS:
        return None
    return (f"This article is {article.get_status_display().lower()}, so it can "
            f"no longer be edited. It has to go back to its writer first.")


class ArticlePagination(PageNumberPagination):
    """20 a page by default; a list may ask for up to 100 (?page_size=)."""
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class ArticleViewSet(viewsets.ModelViewSet):
    """
    Module 1: Manage Editorial Pipeline.

    Plain CRUD covers UC-1.3 (Draft) / UC-1.2 (edit while drafting).
    Everything state-changing is a dedicated action below so each one can
    carry its own role permission and match a single use case 1:1 — this is
    what makes the E-AUTH exception-flow test cases pass without extra work.
    """

    http_method_names = ["get", "post", "patch", "head", "options"]
    pagination_class = ArticlePagination
    # Hero images arrive as multipart alongside the text fields.
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        user = self.request.user
        qs = (Article.objects.select_related("writer", "editor", "issue")
              .prefetch_related("evaluations", "revision_notes")
              .order_by("-updated_at"))
        if user.role == user.Role.WRITER:
            return self._apply_filters(qs.filter(writer=user))
        if user.role == user.Role.GRAPHIC_DESIGNER:
            # UC-1.12: designers lay out issues, not loose articles. Approval
            # alone is an editorial milestone — the handover to production is
            # assignment to an issue, because that is when the article has a
            # page to sit on. An approved article with no issue is still
            # waiting on an editorial decision and is not theirs yet.
            #
            # A consequence worth naming: a standalone web article never
            # reaches a designer, which is correct. Web-only pieces have no
            # print layout.
            qs = qs.filter(
                status__in=[Article.Status.APPROVED, Article.Status.PUBLISHED],
                issue__isnull=False,
            ).exclude(issue__status=("ARCHIVED"))
        return self._apply_filters(qs)

    def _apply_filters(self, qs):
        """UC-1.16: search and narrow the pipeline. Applied after the role
        scope so filtering can never widen what a user is permitted to see."""
        from django.db.models import Q

        p = self.request.query_params

        term = (p.get("q") or "").strip()
        if term:
            qs = qs.filter(
                Q(title__icontains=term)
                | Q(excerpt__icontains=term)
                | Q(brief__icontains=term)
                | Q(category__icontains=term)
                | Q(writer__first_name__icontains=term)
                | Q(writer__last_name__icontains=term)
            )

        # "none" asks for the empty value: no category, no writer, no issue.
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("category"):
            qs = (qs.filter(category="") if p["category"] == "none"
                  else qs.filter(category=p["category"]))
        if p.get("writer"):
            qs = (qs.filter(writer__isnull=True) if p["writer"] == "none"
                  else qs.filter(writer_id=p["writer"]) if p["writer"].isdigit() else qs.none())
        if p.get("issue"):
            qs = (qs.filter(issue__isnull=True) if p["issue"] == "none"
                  else qs.filter(issue_id=p["issue"]) if p["issue"].isdigit() else qs.none())

        if p.get("overdue") == "true":
            from django.utils import timezone
            qs = qs.filter(
                deadline__lt=timezone.now().date(),
                status__in=[Article.Status.OPEN, Article.Status.ASSIGNED,
                            Article.Status.DRAFTING, Article.Status.REVISION_REQUESTED],
            )

        # Sort keys the list offers, mapped to fields. Anything else keeps
        # the default, most recently updated first.
        SORTS = {"updated": "updated_at", "deadline": "deadline", "created": "created_at",
                 "title": "title", "status": "status", "category": "category",
                 "writer": "writer__first_name", "issue": "issue__number"}
        key = (p.get("sort") or "").lstrip("-")
        if key in SORTS:
            field = SORTS[key]
            desc = p["sort"].startswith("-")
            from django.db.models import F
            order = F(field).desc(nulls_last=True) if desc else F(field).asc(nulls_last=True)
            return qs.order_by(order, "-id")
        legacy = {"updated_at", "-updated_at", "deadline", "-deadline",
                  "created_at", "-created_at", "title", "-title"}
        ordering = p.get("sort")
        return qs.order_by(ordering) if ordering in legacy else qs
        # Editor / Publisher / Admin see the full pipeline; Reader/Subscriber
        # never hit this queryset — they're routed to apps.content instead.
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return ArticleListSerializer
        if self.action in ("create", "partial_update"):
            return ArticleCreateSerializer
        return ArticleDetailSerializer

    def get_permissions(self):
        if self.action == "create":
            # Editors write too — leaders, columns, editorials. The
            # constraint is not who may write but who may sign it off.
            return [role_permission("WRITER", "EDITOR")()]
        if self.action == "partial_update":
            # editor_image_edit: an Editor may correct photography and
            # metadata on an article under review; a Writer may edit
            # their own draft. Both routes are scoped by get_queryset.
            return [role_permission("WRITER", "EDITOR")()]
        if self.action in ("pipeline", "facets"):
            # Every writer's workload and the whole list's filters are for
            # the people who manage the pipeline.
            return [role_permission("EDITOR", "PUBLISHER")()]
        if self.action == "calendar":
            return [role_permission("WRITER", "EDITOR", "PUBLISHER")()]
        if self.action == "pull_back":
            # Either role may pull back; which articles each may touch is
            # decided in the view, since it depends on whether the article
            # has been assigned to an issue.
            return [role_permission("EDITOR", "PUBLISHER")()]
        if self.action in ("approve", "override", "assign_to_issue",
                           "assign", "reassign", "set_access", "assign_writer"):
            return [role_permission("EDITOR")()]
        if self.action in ("publish", "sign_off"):
            return [role_permission("PUBLISHER")()]
        if self.action in ("request_revision", "set_category"):
            # Editors review writers' copy; the publisher reviews editors'.
            # Which article each may act on is decided in the view.
            return [role_permission("EDITOR", "PUBLISHER")()]
        # Everything else (lists, details, timelines, the staff archive) is
        # for staff; each role's queryset then narrows what it may see.
        return [staff_permission()]

    def partial_update(self, request, *args, **kwargs):
        refusal = edit_refusal(self.get_object(), request.user, request.data.keys())
        if refusal:
            return Response({"detail": refusal}, status=status.HTTP_409_CONFLICT)
        return super().partial_update(request, *args, **kwargs)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        """UC-1.2 Submit Article for Review, chained into UC-1.11 Generate
        Article Evaluation — the Writer only takes one action; the AI score
        appears automatically on the Editor's queue, matching the wireframes."""
        article = self.get_object()
        if article.writer != request.user:
            return Response({"detail": "Not your article."},
                            status=status.HTTP_403_FORBIDDEN)
        if article.status not in (Article.Status.ASSIGNED, Article.Status.DRAFTING,
                                  Article.Status.REVISION_REQUESTED):
            return Response(
                {"detail": f"Cannot submit an article in status {article.status}."},
                status=status.HTTP_409_CONFLICT,
            )

        # Establish that the draft is finished enough to be worth assessing.
        # Most wasted assessments are not borderline judgements but submissions
        # nobody meant to make — a placeholder left in, two paragraphs, or the
        # same copy sent twice. These checks are mechanical and cost nothing.
        from apps.ai_eval import readiness
        try:
            readiness.check(article, request.user)
        except readiness.NotReady as e:
            return Response(
                {"detail": "This draft is not ready for assessment.",
                 "reasons": e.reasons},
                status=status.HTTP_400_BAD_REQUEST)

        # UC-1.4: snapshot the submitted copy before evaluation so the
        # revision loop keeps a record of what was actually sent.
        last = article.versions.first()
        ArticleVersion.objects.create(
            article=article,
            number=(last.number + 1) if last else 1,
            title=article.title,
            body=article.body,
            excerpt=article.excerpt,
            submitted_by=request.user,
        )

        # Panel comment 8: the writer says how much AI helped. The
        # AI-likelihood check runs once the article goes on to a reviewer.
        from apps.ai_eval import authorship
        ai_use = str(request.data.get("ai_use", "")).upper()
        if ai_use and ai_use not in Article.AiUse.values:
            return Response({"detail": "Choose how much AI helped with this draft."},
                            status=status.HTTP_400_BAD_REQUEST)
        article.ai_use_declared = ai_use

        article.ai_check = {}  # any earlier result was about older copy
        article.status = Article.Status.AWAITING_EVALUATION
        article.save(update_fields=["status", "ai_use_declared", "ai_check", "updated_at"])

        # UC-1.4 E1: an evaluation failure must not strand the article.
        try:
            result = evaluate_article(article)
            evaluation = ArticleEvaluation.objects.create(
                article=article,
                content_hash=readiness.content_hash(article),
                **result)
        except Exception:
            logger.exception("Evaluation failed for article %s", article.pk)
            # No score means no gate: send it on for manual review rather than
            # auto-rejecting work the system failed to assess.
            # Nobody signs off their own copy, assessed or not.
            article.status = (
                Article.Status.PENDING_SIGNOFF
                if article.writer.role in (
                    article.writer.Role.EDITOR, article.writer.Role.ADMIN)
                else Article.Status.UNDER_REVIEW
            )
            article.returned_by_ai = False
            article.save(update_fields=["status", "returned_by_ai", "updated_at"])
            authorship.start(article)
            notify_reviewers(article, f'"{article.title}" awaits review without an automated assessment.')
            return Response(
                {"detail": "Evaluation unavailable; sent for manual review.",
                 "gate": "BYPASSED", "overall_score": None},
                status=status.HTTP_201_CREATED,
            )

        # AI pre-screening gate. Below the threshold the article goes back to the
        # Writer with the AI's suggestions recorded as revision notes; at or above
        # it, the article reaches the Editor with its evaluation attached.
        # Three verdicts, decided here from the score rather than taken from
        # the model's label, so the bands mean the same whichever model
        # produced the number.
        threshold = settings.AI_PASSING_SCORE
        verdict = band_for(evaluation.overall_score)
        passed = verdict == ArticleEvaluation.Verdict.PASS
        rewrite = verdict == ArticleEvaluation.Verdict.REWRITE

        # Quick fixes are line edits, so a draft that needs rework gets
        # guidance instead. A pass keeps its fixes: a good article can still
        # hold a typo, and the reviewer settles those before approving.
        if rewrite:
            evaluation.fixes = []
        evaluation.verdict = verdict
        evaluation.save(update_fields=["verdict", "fixes", "updated_at"])

        article.returned_by_ai = not passed
        if passed:
            # Nobody signs off their own copy. An Editor's article goes to
            # the Publisher, already the final checkpoint before an issue ships.
            article.status = (
                Article.Status.PENDING_SIGNOFF
                if article.writer.role in (
                    article.writer.Role.EDITOR, article.writer.Role.ADMIN)
                else Article.Status.UNDER_REVIEW
            )
        else:
            article.status = Article.Status.REVISION_REQUESTED
            for s_ in evaluation.suggestions:
                RevisionNote.objects.create(
                    article=article,
                    editor=None,
                    section=s_.get("section", ""),
                    note_type=s_.get("note_type", "STRUCTURE"),
                    instruction=s_.get("instruction", "")[:500],
                    priority=s_.get("priority", "MEDIUM"),
                )
        article.save(update_fields=["status", "returned_by_ai", "updated_at"])

        score = evaluation.overall_score
        if passed:
            authorship.start(article)
            n = len(evaluation.fixes)
            extra = f" {n} quick fix{'es' if n != 1 else ''} to settle." if n else ""
            notify_reviewers(article, f'"{article.title}" passed pre-screening and awaits review.{extra}')
        elif rewrite:
            notify(article.writer, Notification.Kind.RETURNED_BY_AI,
                   f'"{article.title}" scored {score} and needs rework rather '
                   f'than line edits. The notes explain what to rethink.',
                   f"/writer/compose/{article.id}")
        else:
            n = len(evaluation.fixes)
            extra = f" {n} quick fix{'es' if n != 1 else ''} suggested." if n else ""
            notify(article.writer, Notification.Kind.RETURNED_BY_AI,
                   f'"{article.title}" scored {score} and was returned for revision.{extra}',
                   f"/writer/compose/{article.id}")

        payload = ArticleEvaluationSerializer(evaluation).data
        # The overlay reads PASSED or RETURNED; the verdict travels separately
        # so a rewrite can be told apart without breaking that contract.
        payload["gate"] = "PASSED" if passed else "RETURNED"
        payload["verdict"] = verdict
        payload["threshold"] = threshold
        return Response(payload, status=status.HTTP_201_CREATED)

    def _fix_refusal(self, article, user):
        """Who may act on quick fixes: the writer while the article is with
        them, and its reviewer while it is under review."""
        role, Role = user.role, user.Role
        own = article.writer_id == user.id
        if article.status in (Article.Status.REVISION_REQUESTED, Article.Status.DRAFTING):
            if not own:
                return Response({"detail": "Only the writer can act on quick fixes "
                                           "while the article is with them."},
                                status=status.HTTP_403_FORBIDDEN)
            return None
        reviewers = {Article.Status.UNDER_REVIEW: (Role.EDITOR, Role.ADMIN),
                     Article.Status.PENDING_SIGNOFF: (Role.PUBLISHER, Role.ADMIN)}
        if article.status in reviewers:
            if own or role not in reviewers[article.status]:
                return Response({"detail": "Only the article's reviewer can act on its "
                                           "quick fixes now."},
                                status=status.HTTP_403_FORBIDDEN)
            return None
        return Response({"detail": "Quick fixes apply only before an article is decided."},
                        status=status.HTTP_409_CONFLICT)

    def _fix_reply(self, article, **extra):
        evaluation = current_evaluation(article)
        return Response({"body": article.body,
                         "evaluation": ArticleEvaluationSerializer(evaluation).data, **extra})

    @action(detail=True, methods=["post"],
            url_path=r"fixes/(?P<fix_id>f\d{1,2})/(?P<decision>apply|dismiss)")
    def decide_fix(self, request, pk=None, fix_id=None, decision=None):
        """Apply or dismiss one quick fix from the latest assessment.

        Applied here against the saved copy, in the same transaction as its
        record, so what an editor sees as accepted is exactly what changed.
        The composer saves pending edits first and reloads the returned
        copy, so autosave cannot undo a fix.
        """
        article = self.get_object()
        refusal = self._fix_refusal(article, request.user)
        if refusal:
            return refusal

        evaluation = current_evaluation(article)
        fix = next((f for f in (evaluation.fixes if evaluation else [])
                    if f.get("id") == fix_id), None)
        if fix is None:
            return Response({"detail": "That fix is not part of the latest assessment."},
                            status=status.HTTP_404_NOT_FOUND)

        try:
            with transaction.atomic():
                FixDecision.objects.create(
                    evaluation=evaluation, fix_id=fix_id, decided_by=request.user,
                    action=(FixDecision.Action.ACCEPTED if decision == "apply"
                            else FixDecision.Action.DISMISSED))
                if decision == "apply":
                    new_body = apply_fix(article.body, fix)
                    if new_body is None:
                        raise LookupError
                    article.body = new_body
                    article.save(update_fields=["body", "updated_at"])
        except IntegrityError:
            return Response({"detail": "That fix has already been decided."},
                            status=status.HTTP_409_CONFLICT)
        except LookupError:
            return Response({"detail": "That passage has changed since the assessment, "
                                       "so this fix no longer applies.",
                             "state": "stale"},
                            status=status.HTTP_409_CONFLICT)
        return self._fix_reply(article)

    @action(detail=True, methods=["post"], url_path="fixes/apply-all")
    def apply_all_fixes(self, request, pk=None):
        """Apply every quick fix still undecided. One that no longer matches,
        because an earlier fix changed the same words, is skipped."""
        article = self.get_object()
        refusal = self._fix_refusal(article, request.user)
        if refusal:
            return refusal
        evaluation = current_evaluation(article)
        applied = 0
        with transaction.atomic():
            for fix in pending_fixes(evaluation):
                new_body = apply_fix(article.body, fix)
                if new_body is None:
                    continue
                _, created = FixDecision.objects.get_or_create(
                    evaluation=evaluation, fix_id=fix["id"],
                    defaults={"decided_by": request.user,
                              "action": FixDecision.Action.ACCEPTED})
                if created:
                    article.body = new_body
                    applied += 1
            if applied:
                article.save(update_fields=["body", "updated_at"])
        return self._fix_reply(article, applied=applied)

    @action(detail=True, methods=["post"], url_path="request-revision")
    def request_revision(self, request, pk=None):
        """UC-1.4 Request Revision. An editor sends a writer's article back
        from review; the publisher sends an editor's article back from
        sign-off, so the publisher's review is a full cycle, not read-only."""
        article = self.get_object()
        role = request.user.role
        Role = request.user.Role
        if article.status == Article.Status.UNDER_REVIEW:
            allowed = role in (Role.EDITOR, Role.ADMIN)
        elif article.status == Article.Status.PENDING_SIGNOFF:
            allowed = role in (Role.PUBLISHER, Role.ADMIN)
        else:
            return Response(
                {"detail": "Revisions can be requested only on an article that is "
                           "under review or awaiting sign-off."},
                status=status.HTTP_409_CONFLICT)
        if not allowed:
            return Response({"detail": "This article is reviewed by "
                                       + ("the publisher." if article.status ==
                                          Article.Status.PENDING_SIGNOFF else "an editor.")},
                            status=status.HTTP_403_FORBIDDEN)
        if article.writer_id == request.user.id:
            return Response({"detail": "You cannot review your own article."},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = RequestRevisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(article=article, editor=request.user)
        notify(article.writer, Notification.Kind.REVISION,
               f'{request.user.get_full_name()} requested revisions on "{article.title}".',
               compose_link(article))
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"], url_path="set-category")
    def set_category(self, request, pk=None):
        """Give an article its category during review or sign-off, so one
        that arrived without one can still move on."""
        from . import categories as cats
        article = self.get_object()
        if article.status in (Article.Status.PUBLISHED, Article.Status.WITHDRAWN):
            return Response({"detail": "A published or withdrawn article keeps its category."},
                            status=status.HTTP_409_CONFLICT)
        try:
            name = cats.clean_article_category(request.data.get("category", ""))
        except Exception:
            name = ""
        if not name:
            return Response({"detail": "Choose a category from the list."},
                            status=status.HTTP_400_BAD_REQUEST)
        article.category = name
        article.save(update_fields=["category", "updated_at"])
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """UC-1.9 Approve Article. An article the pre-screening gate returned
        cannot be approved here — UC-1.8 Override AI is the only route, and it
        requires a written justification so the decision is auditable."""
        article = self.get_object()

        # Approval requires an article that has actually been submitted and
        # assessed. Approving a draft would bypass the pre-screening gate
        # entirely, which is the control the whole pipeline rests on.
        if article.status != Article.Status.UNDER_REVIEW:
            return Response(
                {"detail": f"Only an article under review can be approved "
                           f"(this one is {article.get_status_display().lower()})."},
                status=status.HTTP_409_CONFLICT,
            )

        refusal = needs_category(article, "approving it")
        if refusal:
            return refusal

        refusal = fixes_undecided(article, "approving it")
        if refusal:
            return refusal

        latest = article.evaluations.order_by("-created_at").first()
        if article.returned_by_ai and not (latest and latest.is_overridden):
            return Response(
                {"detail": "This article was returned by pre-screening. "
                           "Use Override AI to approve it with a justification."},
                status=status.HTTP_409_CONFLICT,
            )
        article.status = Article.Status.APPROVED
        article.editor = request.user
        article.save(update_fields=["status", "editor", "updated_at"])
        notify(article.writer, Notification.Kind.APPROVED,
               f'"{article.title}" was approved.',
               f"/writer/compose/{article.id}")
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"], url_path="sign-off")
    def sign_off(self, request, pk=None):
        """Publisher sign-off on editor-authored copy. An editor approving
        their own article would defeat the purpose of the gate, so the
        publisher acts as the second reader."""
        article = self.get_object()

        if article.status != Article.Status.PENDING_SIGNOFF:
            return Response(
                {"detail": "This article is not awaiting sign-off."},
                status=status.HTTP_409_CONFLICT,
            )
        if article.writer_id == request.user.id:
            return Response({"detail": "You cannot sign off your own article."},
                            status=status.HTTP_403_FORBIDDEN)
        refusal = (needs_category(article, "signing it off")
                   or fixes_undecided(article, "signing it off"))
        if refusal:
            return refusal

        # Sign-off resolves the gate the same way an override does: the
        # article has been accepted on a person's judgement, so the flag no
        # longer describes where it sits. Leaving it set made published
        # articles keep appearing in the editor's "returned" group.
        article.status = Article.Status.APPROVED
        article.editor = request.user
        article.returned_by_ai = False
        article.save(update_fields=["status", "editor", "returned_by_ai",
                                    "updated_at"])
        notify(article.writer, Notification.Kind.APPROVED,
               f'"{article.title}" was signed off by the publisher.',
               f"/editor/review/{article.id}")
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"])
    def override(self, request, pk=None):
        """UC-1.5 Verify Override AI — Editor overrides the AI verdict with
        a mandatory justification, then the article is still approved."""
        article = self.get_object()
        serializer = OverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        evaluation = article.evaluations.order_by("-created_at").first()
        if evaluation is None:
            return Response({"detail": "No AI evaluation to override."}, status=status.HTTP_409_CONFLICT)
        refusal = needs_category(article, "approving it")
        if refusal:
            return refusal

        evaluation.is_overridden = True
        evaluation.override_reason = serializer.validated_data["reason"]
        evaluation.overridden_by = request.user
        evaluation.overridden_at = timezone.now()
        evaluation.save()

        # The override resolves the gate's verdict, so the flag no longer
        # applies: the decision now rests with the editor, on record. Leaving
        # it set makes the interface keep offering an override that has
        # already happened.
        article.status = Article.Status.APPROVED
        article.editor = request.user
        article.returned_by_ai = False
        article.save(update_fields=["status", "editor", "returned_by_ai",
                                    "updated_at"])
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=False, methods=["get"])
    def archive(self, request):
        """The published back catalogue.

        Published articles otherwise disappear from every staff view, which
        leaves an editor unable to answer the questions they ask most often:
        what did we run last month, has anyone covered this before, what was
        in Issue 12. For a magazine the back catalogue is the asset, so it
        needs to be reachable rather than merely stored.
        """
        from django.db.models import Q

        qs = (Article.objects
              .filter(status=Article.Status.PUBLISHED)
              .select_related("writer", "editor", "issue")
              .order_by("-published_at"))

        p = request.query_params

        term = (p.get("q") or "").strip()
        if term:
            qs = qs.filter(
                Q(title__icontains=term)
                | Q(excerpt__icontains=term)
                | Q(body__icontains=term)
                | Q(writer__first_name__icontains=term)
                | Q(writer__last_name__icontains=term)
            )

        if p.get("category"):
            qs = qs.filter(category=p["category"])
        if p.get("issue"):
            qs = qs.filter(issue_id=p["issue"])
        if p.get("writer"):
            qs = qs.filter(writer_id=p["writer"])
        if p.get("year"):
            qs = qs.filter(published_at__year=p["year"])

        page = self.paginate_queryset(qs)
        data = ArticleListSerializer(page or qs, many=True).data
        return self.get_paginated_response(data) if page is not None \
            else Response(data)

    @action(detail=False, methods=["get"], url_path="archive-facets")
    def archive_facets(self, request):
        """The filter values that actually exist, so the interface offers only
        categories and years something was published in."""
        from django.db.models.functions import ExtractYear

        qs = Article.objects.filter(status=Article.Status.PUBLISHED)

        years = sorted(
            {y for y in qs.annotate(y=ExtractYear("published_at"))
                          .values_list("y", flat=True) if y},
            reverse=True,
        )
        categories = sorted(
            {c for c in qs.values_list("category", flat=True) if c}
        )

        from apps.issues.models import Issue
        issues = list(
            Issue.objects.filter(articles__status=Article.Status.PUBLISHED)
            .distinct().order_by("-number")
            .values("id", "number", "title")
        )

        return Response({
            "years": years,
            "categories": categories,
            "issues": issues,
            "total": qs.count(),
        })

    @action(detail=False, methods=["get"])
    def calendar(self, request):
        """Deadlines and release dates for a month.

        Missed deadlines are the operational problem this system exists to
        address, and until now the dates were recorded but never shown as a
        timeline. Two caveats are built into the response rather than left to
        the interface to infer:

        Only commissioned work appears. A writer who starts their own draft
        has no deadline, so nothing to place on a date.

        An issue's target date is an intention, not a commitment — nothing
        publishes an issue automatically. The readiness fields travel with it
        so the interface can show a target that cannot be met as exactly that,
        rather than implying a promise the system will not keep.
        """
        from datetime import date

        from apps.issues.models import Issue

        try:
            year = int(request.query_params.get("year", date.today().year))
            month = int(request.query_params.get("month", date.today().month))
        except ValueError:
            return Response({"detail": "Invalid year or month."},
                            status=status.HTTP_400_BAD_REQUEST)

        open_statuses = [Article.Status.ASSIGNED, Article.Status.DRAFTING,
                         Article.Status.REVISION_REQUESTED]

        articles = (self.get_queryset()
                    .filter(deadline__year=year, deadline__month=month)
                    .select_related("writer"))

        today = date.today()
        deadlines = [{
            "id": a.id,
            "kind": "deadline",
            "date": a.deadline.isoformat(),
            "title": a.title,
            "writer": a.writer.get_full_name() if a.writer_id else "Unassigned",
            "status": a.status,
            "is_open": a.status in open_statuses,
            "is_overdue": a.status in open_statuses and a.deadline < today,
        } for a in articles]

        issues = Issue.objects.filter(
            target_release_date__year=year,
            target_release_date__month=month,
        )
        releases = [{
            "id": i.id,
            "kind": "release",
            "date": i.target_release_date.isoformat(),
            "title": f"Issue {i.number} — {i.title}",
            "status": i.status,
            "is_ready": i.is_ready,
            "total_articles": i.total_articles,
            "approved_articles": i.approved_articles,
            "shipped": i.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED),
        } for i in issues]

        return Response({
            "year": year,
            "month": month,
            "events": sorted(deadlines + releases, key=lambda e: e["date"]),
            "open_deadlines": sum(1 for d in deadlines if d["is_open"]),
            "overdue": sum(1 for d in deadlines if d["is_overdue"]),
        })

    @action(detail=False, methods=["get"])
    def facets(self, request):
        """Filter choices for the All articles list, drawn from the articles
        this user may see, so a publisher gets writers without access to the
        staff directory."""
        qs = self.get_queryset().order_by()
        writers = (qs.filter(writer__isnull=False)
                   .values_list("writer_id", "writer__first_name", "writer__last_name")
                   .distinct().order_by("writer__first_name", "writer__last_name"))
        issues = (qs.filter(issue__isnull=False)
                  .values_list("issue_id", "issue__number", "issue__title")
                  .distinct().order_by("-issue__number"))
        return Response({
            "statuses": [{"value": v, "label": l} for v, l in Article.Status.choices],
            "categories": sorted(set(qs.exclude(category="").values_list("category", flat=True))),
            "writers": [{"id": i, "name": f"{f} {l}".strip()} for i, f, l in writers],
            "issues": [{"id": i, "number": n, "title": t} for i, n, t in issues],
            "has_unassigned": qs.filter(writer__isnull=True).exists(),
            "counts": self._view_counts(qs),
        })

    @staticmethod
    def _view_counts(qs):
        """How many articles each quick view on All articles holds, in one
        query. Overdue matches the list's overdue filter."""
        from django.db.models import Count, Q
        S = Article.Status
        late = [S.OPEN, S.ASSIGNED, S.DRAFTING, S.REVISION_REQUESTED]
        return qs.aggregate(
            all=Count("id"),
            open=Count("id", filter=Q(status=S.OPEN)),
            writing=Count("id", filter=Q(status__in=[S.ASSIGNED, S.DRAFTING, S.REVISION_REQUESTED])),
            review=Count("id", filter=Q(status__in=[S.AWAITING_EVALUATION, S.UNDER_REVIEW,
                                                    S.PENDING_SIGNOFF])),
            overdue=Count("id", filter=Q(status__in=late, deadline__lt=timezone.now().date())),
            approved=Count("id", filter=Q(status=S.APPROVED)),
            published=Count("id", filter=Q(status=S.PUBLISHED)),
        )

    @action(detail=False, methods=["get"])
    def pipeline(self, request):
        """UC-1.16 View Pipeline Dashboard. Counts by status, deadline
        pressure, and per-writer workload — the assignment tracking the
        Publisher pipeline view depends on."""
        from datetime import timedelta

        from django.utils import timezone

        qs = self.get_queryset()
        today = timezone.now().date()
        open_statuses = [Article.Status.ASSIGNED, Article.Status.DRAFTING,
                         Article.Status.REVISION_REQUESTED]

        by_status = {}
        for value, _label in Article.Status.choices:
            by_status[value] = qs.filter(status=value).count()

        open_qs = qs.filter(status__in=open_statuses)
        overdue = open_qs.filter(deadline__lt=today)
        near = open_qs.filter(deadline__gte=today,
                              deadline__lte=today + timedelta(days=2))

        workload = {}
        for a in open_qs.select_related("writer"):
            name = a.writer.get_full_name() if a.writer else "Unassigned"
            entry = workload.setdefault(name, {"open": 0, "overdue": 0})
            entry["open"] += 1
            if a.deadline and a.deadline < today:
                entry["overdue"] += 1

        return Response({
            "by_status": by_status,
            "total": qs.count(),
            "open": open_qs.count(),
            "overdue": overdue.count(),
            "due_soon": near.count(),
            "unassigned_to_issue": qs.filter(
                status=Article.Status.APPROVED, issue__isnull=True).count(),
            "workload": [
                {"writer": k, **v}
                for k, v in sorted(workload.items(), key=lambda x: -x[1]["open"])
            ],
            "overdue_articles": ArticleListSerializer(
                overdue.select_related("writer")[:10], many=True).data,
        })

    @action(detail=False, methods=["post"])
    def assign(self, request):
        """UC-1.1 Assign Article. Creates the record in ASSIGNED status and
        hands it to the named Writer with a brief and a deadline."""
        serializer = AssignArticleSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        article = serializer.save()
        # No writer: an open headline in the backlog. Nobody to tell yet.
        notify(article.writer, Notification.Kind.ASSIGNED,
               f'You have been assigned "{article.title}".',
               f"/writer/compose/{article.id}")
        return Response(ArticleDetailSerializer(article).data,
                        status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="assign-writer")
    def assign_writer(self, request, pk=None):
        """Give an open headline from the backlog to a writer. From here it
        follows the normal assignment: Assigned, then drafting."""
        from apps.accounts.models import User

        article = self.get_object()
        if article.status != Article.Status.OPEN:
            return Response({"detail": "Only an open headline can be given to a writer this way."},
                            status=status.HTTP_409_CONFLICT)
        writer = User.objects.filter(pk=request.data.get("writer"), role=User.Role.WRITER,
                                     is_active=True, is_suspended=False).first()
        if writer is None:
            return Response({"writer": ["Choose an active writer."]},
                            status=status.HTTP_400_BAD_REQUEST)
        if request.data.get("deadline"):
            from rest_framework.fields import DateField
            article.deadline = DateField().run_validation(request.data["deadline"])

        article.writer = writer
        article.status = Article.Status.ASSIGNED
        article.assigned_by = article.assigned_by or request.user
        article.save(update_fields=["writer", "status", "deadline", "assigned_by", "updated_at"])
        notify(writer, Notification.Kind.ASSIGNED,
               f'You have been assigned "{article.title}".',
               f"/writer/compose/{article.id}")
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["get"])
    def timeline(self, request, pk=None):
        """UC-1.17: the article's journey, assembled from the records that
        already exist — assignment, submissions, evaluations, revision notes,
        and publication. Nothing new is stored to produce this."""
        article = self.get_object()
        events = []

        events.append({
            "at": article.created_at,
            "kind": "created",
            "title": ("Added to the backlog" if not article.writer_id
                      else "Assigned" if article.assigned_by else "Draft started"),
            "detail": (f"{article.assigned_by.get_full_name()} added this headline"
                       if not article.writer_id
                       else f"{article.assigned_by.get_full_name()} assigned this to "
                            f"{article.writer.get_full_name()}"
                       if article.assigned_by
                       else f"{article.writer.get_full_name()} started the draft"),
        })

        for v in article.versions.all().order_by("number"):
            events.append({
                "at": v.created_at,
                "kind": "submitted",
                "title": f"Submitted (v{v.number})",
                "detail": (f"{v.submitted_by.get_full_name()} submitted "
                           f"{v.word_count} words"
                           if v.submitted_by else f"{v.word_count} words"),
            })

        # An editor's own article goes to the publisher, and comes back to
        # its author, who is an editor: say so rather than "writer".
        by_staff = bool(article.writer_id) and article.writer.role in (
            article.writer.Role.EDITOR, article.writer.Role.ADMIN)
        for e in article.evaluations.all().order_by("created_at"):
            passed = e.overall_score >= settings.AI_PASSING_SCORE
            events.append({
                "at": e.created_at,
                "kind": "evaluated" if passed else "returned",
                "title": f"Pre-screening scored {e.overall_score}",
                "detail": (("Passed to the publisher for sign-off" if by_staff
                            else "Passed to the editor's queue") if passed
                           else f"Below the passing mark of {settings.AI_PASSING_SCORE}, "
                                f"returned to the {'author' if by_staff else 'writer'}"),
            })
            if e.is_overridden:
                events.append({
                    "at": e.overridden_at or e.created_at,
                    "kind": "override",
                    "title": "AI verdict overridden",
                    "detail": (f"{e.overridden_by.get_full_name()}: {e.override_reason}"
                               if e.overridden_by else e.override_reason),
                })

        for n in article.revision_notes.filter(editor__isnull=False):
            events.append({
                "at": n.created_at,
                "kind": "revision",
                "title": "Revision requested",
                "detail": f"{n.editor.get_full_name()} — {n.instruction[:110]}",
            })

        if article.status in (Article.Status.APPROVED, Article.Status.PUBLISHED):
            events.append({
                "at": article.updated_at,
                "kind": "approved",
                "title": "Approved",
                "detail": (f"Approved by {article.editor.get_full_name()}"
                           if article.editor else "Approved"),
            })

        if article.published_at:
            events.append({
                "at": article.published_at,
                "kind": "published",
                "title": "Published",
                "detail": (f"Released with Issue #{article.issue.number}"
                           if article.issue else "Published as a standalone article"),
            })

        if article.status == Article.Status.WITHDRAWN:
            events.append({
                "at": article.updated_at,
                "kind": "withdrawn",
                "title": "Withdrawn",
                "detail": article.withdrawal_reason or "No reason recorded",
            })

        events.sort(key=lambda e: e["at"])
        return Response(events)

    @action(detail=True, methods=["post"])
    def reassign(self, request, pk=None):
        """UC-1.1 A3: move an assignment to a different Writer, for reallocation
        when the original Writer cannot deliver. Any draft so far goes with
        it, so the new Writer does not start from nothing."""
        from apps.accounts.models import User

        article = self.get_object()
        if article.status not in (Article.Status.ASSIGNED, Article.Status.DRAFTING):
            return Response(
                {"detail": "Only an article that has not been submitted can be reassigned."},
                status=status.HTTP_409_CONFLICT,
            )
        writer = User.objects.filter(pk=request.data.get("writer"), role=User.Role.WRITER,
                                     is_active=True, is_suspended=False).first()
        if writer is None:
            return Response({"writer": ["Choose an active writer."]},
                            status=status.HTTP_400_BAD_REQUEST)
        if writer.pk == article.writer_id:
            return Response({"writer": ["The article is already with this writer."]},
                            status=status.HTTP_400_BAD_REQUEST)

        if request.data.get("deadline"):
            from rest_framework.fields import DateField
            # Parsed, not stored as sent: a string in a date field breaks
            # every later comparison with today.
            article.deadline = DateField().run_validation(request.data["deadline"])

        previous = article.writer
        article.writer = writer
        article.save(update_fields=["writer", "deadline", "updated_at"])
        notify(writer, Notification.Kind.ASSIGNED,
               f'"{article.title}" has been reassigned to you.',
               f"/writer/compose/{article.id}")
        # The previous writer would otherwise find it gone from their
        # dashboard with no word why.
        notify(previous, Notification.Kind.ASSIGNED,
               f'"{article.title}" has been moved to another writer.', "/writer")
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"], url_path="pull-back")
    def pull_back(self, request, pk=None):
        """Return an approved article to review.

        Approval is reversible until publication: an editor who approved too
        early needs a way back that is not withdrawal, which is destructive and
        removes the article from its issue.
        """
        article = self.get_object()

        if article.status != Article.Status.APPROVED:
            return Response(
                {"detail": f"Only an approved article can be pulled back "
                           f"(this one is {article.get_status_display().lower()})."},
                status=status.HTTP_409_CONFLICT,
            )

        # Approval is not the handover — assignment to an issue is. Until
        # then the article is still editorial and an editor may correct their
        # own decision. Once a publisher is planning an issue around it, only
        # they should be able to take it out.
        is_publisher = request.user.role in (
            request.user.Role.PUBLISHER, request.user.Role.ADMIN
        ) or request.user.is_superuser

        if article.issue_id and not is_publisher:
            return Response(
                {"detail": f"This article is in Issue #{article.issue.number}. "
                           f"Only the publisher can pull it back now."},
                status=status.HTTP_403_FORBIDDEN,
            )

        reason = (request.data.get("reason") or "").strip()
        if len(reason) < 5:
            return Response({"detail": "Give a reason for pulling this back."},
                            status=status.HTTP_400_BAD_REQUEST)

        # A pull-back must never leave an issue quietly unpublishable. Removing
        # the article corrects the readiness count, the same cascade UC-1.10
        # defines for withdrawal.
        left_issue = None
        if article.issue_id:
            left_issue = article.issue
            article.issue = None
            article.is_premium = False

        article.status = Article.Status.UNDER_REVIEW
        article.save(update_fields=["status", "issue", "is_premium", "updated_at"])

        if left_issue:
            contents_changed(left_issue, f'"{article.title[:120]}" was taken out.')
            from apps.accounts.models import User
            from apps.notifications.services import notify_many
            notify_many(
                User.objects.filter(role=User.Role.PUBLISHER, is_active=True),
                Notification.Kind.REVISION,
                f'"{article.title}" was pulled out of Issue #{left_issue.number}.',
                f"/publisher/issue/{left_issue.id}",
            )

        RevisionNote.objects.create(
            article=article, editor=request.user, section="",
            note_type="STRUCTURE",
            instruction=f"Pulled back from approved: {reason}",
            priority="HIGH",
        )
        notify(article.writer, Notification.Kind.REVISION,
               f'"{article.title}" was pulled back into review.',
               f"/writer/compose/{article.id}")
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"], url_path="set-access")
    def set_access(self, request, pk=None):
        """Choose whether an article is free or subscriber-only.

        Assignment to an issue defaults it to premium, since the issue is the
        paid product — but an editor may want a piece from the issue running
        free to draw readers in, or a standalone feature behind the paywall.
        """
        article = self.get_object()
        article.is_premium = bool(request.data.get("is_premium"))
        article.save(update_fields=["is_premium", "updated_at"])
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        """UC-1.10 Withdraw Article. Removes an unpublished article from the
        active pipeline and corrects any issue it belonged to."""
        article = self.get_object()

        if article.status == Article.Status.PUBLISHED:
            return Response(
                {"detail": "A published article cannot be withdrawn; "
                           "archive its issue instead."},
                status=status.HTTP_409_CONFLICT,
            )
        if article.status == Article.Status.WITHDRAWN:
            return Response({"detail": "Already withdrawn."},
                            status=status.HTTP_409_CONFLICT)

        if (request.user.role == request.user.Role.WRITER
                and article.writer_id != request.user.id):
            return Response({"detail": "Not your article."},
                            status=status.HTTP_403_FORBIDDEN)

        serializer = WithdrawSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # UC-1.10 A1: leaving it in an issue would corrupt the readiness count.
        # Withdrawal is permitted even from a closed issue — a legal or
        # factual problem cannot wait for a reopening — but the publisher is
        # told, because they planned a layout around those contents.
        left_issue = article.issue
        was_closed_issue = article.issue if (
            article.issue_id and article.issue.is_closed) else None
        article.issue = None
        article.status = Article.Status.WITHDRAWN
        article.withdrawal_reason = serializer.validated_data["reason"]
        article.save(update_fields=["issue", "status", "withdrawal_reason",
                                    "updated_at"])

        contents_changed(left_issue, f'"{article.title[:120]}" was withdrawn.')
        if was_closed_issue:
            from apps.accounts.models import User
            from apps.notifications.services import notify_many
            notify_many(
                User.objects.filter(role=User.Role.PUBLISHER, is_active=True),
                Notification.Kind.REVISION,
                f'"{article.title}" was taken out of closed Issue '
                f"#{was_closed_issue.number}.",
                f"/publisher/issue/{was_closed_issue.id}",
            )
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"], url_path="assign-issue")
    def assign_to_issue(self, request, pk=None):
        """UC-1.11 Assign Article to Issue. Only approved articles can be
        assigned, and only to an issue that still accepts them."""
        from apps.issues.models import Issue

        article = self.get_object()
        refusal = needs_category(article, "placing it in an issue")
        if refusal:
            return refusal
        if article.status != Article.Status.APPROVED:
            return Response(
                {"detail": "Only an approved article can be assigned to an issue."},
                status=status.HTTP_409_CONFLICT,
            )

        issue_id = request.data.get("issue")
        before = article.issue
        if before and str(before.pk) == str(issue_id):
            return Response(ArticleDetailSerializer(article).data)
        if before and before.is_closed:
            return Response(
                {"detail": f"Issue #{before.number} is closed and its contents "
                           f"are fixed. Ask the publisher to reopen it."},
                status=status.HTTP_409_CONFLICT)

        if issue_id in (None, ""):
            # Leaving an issue makes it a free standalone web piece.
            article.issue = None
            article.is_premium = False
            article.issue_order = 0
            article.save(update_fields=["issue", "is_premium", "issue_order",
                                        "updated_at"])
            contents_changed(before, f'"{article.title[:120]}" was taken out.')
            return Response(ArticleDetailSerializer(article).data)

        try:
            issue = Issue.objects.get(pk=issue_id)
        except Issue.DoesNotExist:
            return Response({"detail": "Issue not found."},
                            status=status.HTTP_404_NOT_FOUND)

        if issue.is_closed:
            # UC-2.2: a closed issue has a fixed table of contents. The
            # message names the way back rather than just refusing, because
            # the publisher can reopen it and the editor needs to know that.
            detail = (f"Issue #{issue.number} is closed and its contents are "
                      f"fixed. Ask the publisher to reopen it.")
            if issue.status in (Issue.Status.PUBLISHED, Issue.Status.ARCHIVED):
                detail = f"Issue #{issue.number} has already been published."
            return Response({"detail": detail}, status=status.HTTP_409_CONFLICT)

        # The issue is the paid product (UC-8.2).
        article.issue = issue
        article.is_premium = True
        # A newcomer goes last; the publisher moves it from there.
        article.issue_order = (issue.articles.aggregate(n=Max("issue_order"))["n"] or 0) + 1
        article.save(update_fields=["issue", "is_premium", "issue_order", "updated_at"])
        contents_changed(before, f'"{article.title[:120]}" was taken out.')
        contents_changed(issue, f'"{article.title[:120]}" was added.')
        return Response(ArticleDetailSerializer(article).data)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """UC-2.5, standalone path: publish an approved article that is not
        assigned to an issue. Issue-bound articles publish via the issue."""
        article = self.get_object()
        try:
            publish_article(article, request.user)
        except NotReady as exc:
            return Response({"detail": exc.reasons[0], "reasons": exc.reasons},
                            status=status.HTTP_409_CONFLICT)
        return Response(ArticleDetailSerializer(article).data)


class ArticleImageViewSet(viewsets.ModelViewSet):
    """Inline article images (UC-1.2). Uploaded by the Writer while composing
    or by the Editor during review; handed to the Designer for the replica."""

    serializer_class = ArticleImageSerializer
    parser_classes = [MultiPartParser, FormParser]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_permissions(self):
        return [role_permission("WRITER", "EDITOR", "PUBLISHER", "GRAPHIC_DESIGNER")()]

    def get_queryset(self):
        user = self.request.user
        qs = ArticleImage.objects.select_related("article")
        # A writer sees the photographs on their own articles only; a
        # designer, those on approved copy they are laying out.
        if user.role == user.Role.WRITER:
            qs = qs.filter(article__writer=user)
        elif user.role == user.Role.GRAPHIC_DESIGNER:
            qs = qs.filter(article__status__in=[Article.Status.APPROVED, Article.Status.PUBLISHED])
        article = self.request.query_params.get("article")
        return qs.filter(article_id=article) if article else qs

    def perform_create(self, serializer):
        """Only the authoring Writer or an Editor may attach images. The
        endpoint previously accepted any authenticated user, which would have
        let a reader post to it."""
        from rest_framework.exceptions import PermissionDenied

        article = serializer.validated_data["article"]
        user = self.request.user
        allowed = (
            user.role in (user.Role.EDITOR, user.Role.ADMIN)
            or article.writer_id == user.id
        )
        if not allowed:
            raise PermissionDenied("You cannot add images to this article.")
        refusal = edit_refusal(article, user, PHOTO_FIELDS)
        if refusal:
            raise PermissionDenied(refusal)
        serializer.save(uploaded_by=user)

    def perform_destroy(self, instance):
        from rest_framework.exceptions import PermissionDenied

        user = self.request.user
        allowed = (
            user.role in (user.Role.EDITOR, user.Role.ADMIN)
            or instance.article.writer_id == user.id
        )
        if not allowed:
            raise PermissionDenied("You cannot remove images from this article.")
        refusal = edit_refusal(instance.article, user, PHOTO_FIELDS)
        if refusal:
            raise PermissionDenied(refusal)
        instance.delete()


class CategoryViewSet(viewsets.GenericViewSet):
    """Managed categories.

      GET  categories/   the active list, for every category picker
                         (?all=1 adds archived ones, for administrators)
      POST categories/   an editor creates one from the picker

    Renaming and archiving are done by an administrator on the admin site,
    where a rename also moves the articles filed under the old name.
    """

    serializer_class = CategorySerializer

    def get_permissions(self):
        if self.action in ("create", "suggest"):
            return [role_permission("EDITOR")()]
        # Staff only: readers filter by the categories on published articles.
        return [role_permission("WRITER", "EDITOR", "PUBLISHER", "GRAPHIC_DESIGNER")()]

    def list(self, request):
        from django.db.models import Count
        qs = Category.objects.all()
        if not (request.query_params.get("all") == "1" and request.user.role == "ADMIN"):
            qs = qs.filter(is_active=True)
        counts = dict(Article.objects.exclude(category="").values_list("category")
                      .annotate(n=Count("id")).values_list("category", "n"))
        for c in qs:
            c.article_count = counts.get(c.name, 0)
        return Response(CategorySerializer(qs, many=True).data)

    def create(self, request):
        name = categories.normalise(request.data.get("name"))
        existing = categories.find(name)
        if existing and existing.is_active:
            # Typed a name that already exists: hand back that one, so the
            # picker selects it instead of showing an error.
            existing.article_count = Article.objects.filter(category=existing.name).count()
            return Response(CategorySerializer(existing).data, status=status.HTTP_200_OK)
        if existing:
            return Response(
                {"name": [f'"{existing.name}" is archived. Ask an administrator to restore it.']},
                status=status.HTTP_409_CONFLICT)
        serializer = CategorySerializer(data={"name": name})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                cat = serializer.save(created_by=request.user)
        except IntegrityError:
            # Two editors typed the same new name at once; the first wins.
            cat = categories.find(name)
        cat.article_count = 0
        return Response(CategorySerializer(cat).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    def suggest(self, request):
        """POST categories/suggest/ {topic, brief}: the section the AI would
        file this topic under, for the assign form to fill in. The editor can
        change it. When the AI is off, slow or unclear the answer is simply
        no suggestion (available: false), never an error the form must handle.
        """
        from apps.ai_eval.services import EvaluationError, suggest_category

        topic = " ".join(str(request.data.get("topic", "")).split())
        brief = str(request.data.get("brief", ""))
        if len(topic) < 3:
            return Response({"topic": ["Type a topic first."]},
                            status=status.HTTP_400_BAD_REQUEST)
        names = list(Category.objects.filter(is_active=True)
                     .order_by("name").values_list("name", flat=True))
        try:
            result = suggest_category(topic, brief, names)
        except EvaluationError:
            return Response({"category": "", "reason": "", "available": False})
        except Exception:  # timeout, network, rate limit: the editor picks instead
            logger.warning("Category suggestion failed", exc_info=True)
            return Response({"category": "", "reason": "", "available": False})
        return Response({**result, "available": True})

