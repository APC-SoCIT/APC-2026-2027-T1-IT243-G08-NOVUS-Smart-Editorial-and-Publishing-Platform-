"""Two things a reviewer needs from an assessment besides a score.

"Did you fix it?" checks the notes from the last round against the new copy.
"Facts to verify" lists what a person should look up. The model does not say
whether a fact is right: it cannot know, and a confident guess is worse than
a list. Neither changes the score or decides where an article goes.
"""
from django.conf import settings

from .fixes import finds

STATUSES = {"FIXED", "PARTLY", "NOT_FIXED"}
KINDS = {"NAME", "FIGURE", "DATE", "QUOTE", "CLAIM"}


def notes_to_check(article):
    """Notes given since the previous submission, plus any older one the last
    assessment did not find fully fixed, so a note cannot be outwaited.
    Editors' notes come first: a person asked for those."""
    if article.pk is None:
        return []
    versions = list(article.versions.order_by("-created_at", "-number")[:2])
    if len(versions) < 2:
        return []   # a first submission has nothing to follow up
    previous = versions[1]
    last = article.evaluations.order_by("-created_at").first()
    open_ids = [c.get("note_id") for c in (last.note_checks if last else [])
                if c.get("status") != "FIXED"]
    notes = [n for n in article.revision_notes.select_related("editor")
             if n.created_at >= previous.created_at or n.pk in open_ids]
    notes.sort(key=lambda n: (n.editor_id is None, -n.created_at.timestamp()))
    return notes[:settings.AI_MAX_NOTE_CHECKS]


def notes_text(notes):
    """The notes as the model reads them, ahead of the article."""
    if not notes:
        return ""
    lines = [f"{i}. {'[' + n.section + '] ' if n.section else ''}{' '.join(n.instruction.split())}"
             for i, n in enumerate(notes, 1)]
    return "Notes from the last round:\n" + "\n".join(lines) + "\n\n"


def clean_note_checks(raw, notes):
    """One entry for every note sent, in order. One the model skipped or
    answered oddly says so, rather than vanishing or passing as fixed."""
    answers = {}
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        try:
            answers.setdefault(int(c.get("note")), c)
        except (TypeError, ValueError):
            continue
    out = []
    for i, n in enumerate(notes, 1):
        c = answers.get(i, {})
        status = str(c.get("status", "")).upper().replace(" ", "_")
        out.append({
            "note_id": n.pk, "section": n.section, "instruction": n.instruction,
            "note_type": n.note_type, "priority": n.priority,
            "from": n.editor.get_full_name() if n.editor else "",
            "status": status if status in STATUSES else "NOT_CHECKED",
            "comment": str(c.get("comment", "")).strip()[:300],
        })
    return out


def clean_facts(raw, article):
    """Keep only facts whose words are really in the article, so the list
    never sends an editor to verify something the writer did not write."""
    where = " ".join([article.title or "", article.excerpt or "", article.body or ""])
    out, seen = [], set()
    for f in raw if isinstance(raw, list) else []:
        if not isinstance(f, dict):
            continue
        text = " ".join(str(f.get("text", "")).split())
        if not text or len(text) > 250 or text.lower() in seen or not finds(where, text):
            continue
        seen.add(text.lower())
        kind = str(f.get("kind", "")).upper()
        out.append({"text": text, "kind": kind if kind in KINDS else "CLAIM",
                    "check": str(f.get("check", "")).strip()[:200]})
        if len(out) >= settings.AI_MAX_FACTS:
            break
    return out
