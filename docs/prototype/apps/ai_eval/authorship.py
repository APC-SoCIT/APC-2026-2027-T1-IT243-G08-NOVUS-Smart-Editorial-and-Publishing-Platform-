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


def check_text(text):
    """Ask Sapling how likely the text is AI-generated. Never raises: the
    result always says whether the check was made."""
    now = timezone.now().isoformat()
    key = settings.SAPLING_API_KEY
    if not key:
        return {"status": "UNAVAILABLE", "reason": "not configured", "checked_at": now}

    sample = _clip(text, settings.SAPLING_MAX_CHARS)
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
        "partial": len(sample) < len(text),
        "top_sentences": [s for s in sentences if s["score"] >= 50 and s["sentence"]][:3],
        "checked_at": now,
    }


def start(article):
    """Begin the check in the background, so it runs alongside the quality
    assessment instead of adding its time to the writer's wait."""
    return _pool.submit(check_text, plain_text(article.body))


def record(article, future):
    """Save the check's result on the article. Safe to call on any path."""
    try:
        result = future.result(timeout=settings.SAPLING_TIMEOUT_SECONDS + 2)
    except Exception:
        logger.warning("AI-likelihood check did not finish", exc_info=True)
        result = {"status": "UNAVAILABLE", "reason": "detector did not answer",
                  "checked_at": timezone.now().isoformat()}
    article.ai_check = result
    article.save(update_fields=["ai_check", "updated_at"])
    return result
