"""Panel comment 8: is an article the writer's own work or AI work?

Two signals, both shown to the editor and neither deciding anything:
  1. what the writer declares when submitting (Article.ai_use_declared), and
  2. an AI-likelihood score from Sapling's detector (Article.ai_check).

Detectors are known to misjudge some human writing, Philippine English and
Taglish included, so the score is advisory: it never blocks, returns or
rejects an article. When the detector is off or fails, the check is simply
recorded as unavailable.
"""
import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
from django.conf import settings
from django.utils import timezone
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)

SAPLING_URL = "https://api.sapling.ai/api/v1/aidetect"
_pool = ThreadPoolExecutor(max_workers=2)


def plain_text(body_html):
    """The article as readable text: paragraphs kept apart, entities decoded."""
    text = re.sub(r"</(p|h[1-6]|li|blockquote)>|<br\s*/?>", "\n", body_html or "", flags=re.I)
    text = html.unescape(strip_tags(text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _clip(text, limit):
    """At most `limit` characters, ending at a sentence where possible."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind(".\n"), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > limit * 0.6 else cut


def sample_text(text, limit):
    """What is sent to the detector. A long article is read at its start,
    middle and end for the same money, so AI text pasted further down is no
    longer missed."""
    if len(text) <= limit:
        return text
    part = limit // 3 - 2
    tail = text[-part:]
    middle = text[(len(text) - part) // 2:][:part]

    def from_sentence(chunk):
        m = re.search(r"[.!?]\s+", chunk[:part // 2])
        return chunk[m.end():] if m else chunk
    return "\n\n".join([_clip(text, part), _clip(from_sentence(middle), part), from_sentence(tail)])


def check_text(text):
    """Ask Sapling how likely the text is AI-generated. Never raises: the
    result always says whether the check was made."""
    now = timezone.now().isoformat()
    key = settings.SAPLING_API_KEY
    if not key:
        return {"status": "UNAVAILABLE", "reason": "not configured", "checked_at": now}

    sample = sample_text(text, settings.SAPLING_MAX_CHARS)
    try:
        r = httpx.post(SAPLING_URL, timeout=settings.SAPLING_TIMEOUT_SECONDS, json={
            "key": key, "text": sample, "sent_scores": True,
            # Unpublished copy: ask Sapling not to keep it (RA 10173).
            "zero_retention": True,
        })
        r.raise_for_status()
        data = r.json()
        score = float(data["score"])
    except Exception as exc:  # network, timeout, quota (402/429), bad reply
        logger.warning("AI-likelihood check failed: %s", exc)
        return {"status": "UNAVAILABLE", "reason": "detector did not answer", "checked_at": now}

    sentences = sorted(
        ({"sentence": str(s.get("sentence", "")).strip()[:300],
          "score": round(float(s.get("score", 0)) * 100)}
         for s in data.get("sentence_scores") or [] if isinstance(s, dict)),
        key=lambda s: -s["score"])
    return {
        "status": "CHECKED",
        "likelihood": round(score * 100),
        "verdict": data.get("verdict", ""),
        "low_confidence": bool(data.get("low_confidence")),
        "checked_chars": len(sample),
        "total_chars": len(text),
        "partial": len(text) > settings.SAPLING_MAX_CHARS,
        "sampled": "START_MIDDLE_END" if len(text) > settings.SAPLING_MAX_CHARS else "WHOLE",
        "top_sentences": [s for s in sentences if s["score"] >= 50 and s["sentence"]][:3],
        "checked_at": now,
    }


def _mark_own_fixes(article, result):
    """Note any flagged sentence that holds a NOVUS quick fix someone
    accepted: those words are the platform's, not evidence about the writer."""
    from .models import FixDecision
    accepted = [" ".join(f["replacement"].split()).lower()
                for d in (FixDecision.objects
                          .filter(evaluation__article=article, action=FixDecision.Action.ACCEPTED)
                          .select_related("evaluation"))
                for f in d.evaluation.fixes or [] if f.get("id") == d.fix_id]
    for s in result.get("top_sentences", []):
        text = " ".join(s["sentence"].split()).lower()
        s["has_quick_fix"] = any(a in text or text in a for a in accepted)
    return result


def _run(article_id, text):
    """Check and save. Writes only its own column, so it cannot undo a
    decision an editor makes while the detector is still thinking."""
    from apps.editorial.models import Article
    article = Article.objects.get(pk=article_id)
    result = _mark_own_fixes(article, check_text(text))
    Article.objects.filter(pk=article_id).update(ai_check=result)


def _run_in_background(article_id, text):
    from django.db import connection
    try:
        _run(article_id, text)
    except Exception:
        logger.exception("AI-likelihood check failed for article %s", article_id)
    finally:
        connection.close()


def start(article):
    """Check an article that is on its way to a reviewer. The writer does not
    wait for it: the page says it is running until the answer is saved."""
    text = plain_text(article.body)
    article.ai_check = {"status": "PENDING", "checked_at": timezone.now().isoformat()}
    article.save(update_fields=["ai_check", "updated_at"])
    if settings.SAPLING_IN_BACKGROUND and settings.SAPLING_API_KEY:
        _pool.submit(_run_in_background, article.pk, text)
    else:
        _run(article.pk, text)
        article.refresh_from_db(fields=["ai_check"])
