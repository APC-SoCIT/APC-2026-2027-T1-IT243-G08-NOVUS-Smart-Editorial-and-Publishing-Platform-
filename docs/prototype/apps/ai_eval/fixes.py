"""
Quick fixes: exact line edits the assessment proposes for mechanical problems.

The model sees the article with its tags stripped but its HTML entities left
in place, so a quoted passage may read "&amp;" where the editor shows "&".
Every lookup therefore tries both forms, and only ever inside text — a match
that spans a tag is treated as not found, because replacing across markup
would corrupt the document.
"""
import html
import re

from django.conf import settings

TAG = re.compile(r"(<[^>]*>)")


_GAP = r"(?:\s|&nbsp;)+"
_SAME = {"'": "['\u2018\u2019]", "\u2018": "['\u2018\u2019]", "\u2019": "['\u2018\u2019]",
         '"': '["\u201c\u201d]', "\u201c": '["\u201c\u201d]', "\u201d": '["\u201c\u201d]'}


def _pattern(text):
    """The passage as a search: entities in either form, any run of spaces,
    and straight or curly quotes. The model often retypes a curly apostrophe
    as a straight one, which used to lose an otherwise good fix."""
    words = []
    for word in html.unescape(text).split():
        out = ""
        for ch in word:
            escaped = html.escape(ch, quote=False)
            plain = _SAME.get(ch, re.escape(ch))
            out += plain if escaped == ch else f"(?:{re.escape(escaped)}|{plain})"
        words.append(out)
    return re.compile(_GAP.join(words)) if words else None


def _positions(body, original):
    """Every place the passage appears inside a single text node."""
    pattern = _pattern(original)
    hits, offset = {}, 0
    for part in TAG.split(body or "") if pattern else []:
        if part and not part.startswith("<"):
            start = 0
            while (m := pattern.search(part, start)):
                hits[offset + m.start()] = m.group(0)
                start = m.start() + 1
        offset += len(part)
    return hits


def apply_fix(body, fix):
    """The body with the fix applied, or None if the passage is no longer
    there exactly once — edited away, or now ambiguous."""
    hits = _positions(body, fix["original"])
    if len(hits) != 1:
        return None
    (pos, matched), = hits.items()
    replacement = html.escape(html.unescape(fix["replacement"]), quote=False)
    if "\u2019" in matched:  # keep the copy's own curly apostrophes
        replacement = re.sub(r"(?<=\w)'", "\u2019", replacement)
    return body[:pos] + replacement + body[pos + len(matched):]


def clean_fixes(raw, body):
    """Keep only fixes that can be applied as proposed: a real change, a
    passage short enough to be a line edit, and one found exactly once."""
    out, seen = [], set()
    for f in raw or []:
        if len(out) >= settings.AI_MAX_FIXES:
            break
        if not isinstance(f, dict):
            continue
        original = str(f.get("original", "")).strip()
        replacement = str(f.get("replacement", "")).strip()
        if (not original or not replacement or original == replacement
                or len(original) > 300 or len(replacement) > 400 or original in seen):
            continue
        if len(_positions(body, original)) != 1:
            continue
        seen.add(original)
        note_type = str(f.get("note_type", "GRAMMAR")).upper()
        out.append({
            "id": f"f{len(out) + 1}",
            "original": original,
            "replacement": replacement,
            "reason": str(f.get("reason", "")).strip()[:200],
            "note_type": note_type if note_type in ("GRAMMAR", "TONE") else "GRAMMAR",
        })
    return out


def finds(body, passage):
    """Whether the passage is in the copy, across bold, links and quote styles."""
    pattern = _pattern(passage)
    text = " ".join(html.unescape(TAG.sub(" ", body or "")).split())
    joined = " ".join(html.unescape(TAG.sub("", body or "")).split())
    return bool(pattern and (pattern.search(text) or pattern.search(joined)))


def by_hand(raw, kept, body):
    """Errors the model found that cannot be applied with one click, because
    the passage appears more than once or runs across bold or a link. They
    become notes, so an error is never found and then silently dropped."""
    done = {f["original"] for f in kept}
    text = " ".join(html.unescape(TAG.sub("", body or "")).split())
    out = []
    for f in raw or []:
        if not isinstance(f, dict):
            continue
        original = str(f.get("original", "")).strip()
        replacement = str(f.get("replacement", "")).strip()
        pattern = _pattern(original)
        if (not pattern or not replacement or original == replacement or original in done
                or len(original) > 200 or len(replacement) > 200 or not pattern.search(text)):
            continue
        done.add(original)
        out.append({"section": "Line edit", "note_type": "GRAMMAR", "priority": "MEDIUM",
                    "instruction": f"Change \u201c{original}\u201d to \u201c{replacement}\u201d."})
    return out[:settings.AI_MAX_FIXES]


def pending_fixes(evaluation):
    """Quick fixes nobody has applied, dismissed or edited away yet."""
    if evaluation is None:
        return []
    states = fix_states(evaluation)
    return [f for f in evaluation.fixes or [] if states.get(f["id"]) == "pending"]


def band_for(score):
    if score >= settings.AI_PASSING_SCORE:
        return "PASS"
    if score < settings.AI_REWRITE_BELOW:
        return "REWRITE"
    return "REVISE"


def fix_states(evaluation):
    """fix id -> accepted | dismissed | stale | pending, against the copy as
    it stands now."""
    cached = getattr(evaluation, "_fix_states", None)
    if cached is not None:
        return cached
    decided = dict(evaluation.fix_decisions.values_list("fix_id", "action"))
    body = evaluation.article.body
    states = {}
    for f in evaluation.fixes or []:
        action = decided.get(f["id"])
        if action:
            states[f["id"]] = action.lower()
        elif len(_positions(body, f["original"])) != 1:
            states[f["id"]] = "stale"
        else:
            states[f["id"]] = "pending"
    evaluation._fix_states = states
    return states


def all_resolved(evaluation):
    """True once every fix has been accepted, dismissed or overtaken."""
    states = fix_states(evaluation)
    return bool(states) and "pending" not in states.values()
