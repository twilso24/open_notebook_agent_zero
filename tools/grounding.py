"""Build bounded grounding text from selected notebook sources and notes."""

from collections import Counter
from itertools import chain

FULL_TEXT_CAP = 8000


def selected_notes(notes, context_config):
    """Keep only notes explicitly enabled in the context request."""
    statuses = context_config.get("notes") or {}
    return [
        note for note in notes or []
        if isinstance(note, dict) and statuses.get(note.get("id")) == "full content"
    ]


def build_grounding(sources, budget=50000, *, notes=()):
    parts = []
    warnings = []
    limited = Counter()
    meta = {"sources": [], "notes": [], "total_chars": 0, "warning": ""}
    separator = "\n\n"
    items = chain(((src, False) for src in sources), ((note, True) for note in notes))
    for item, is_note in items:
        title = item.get("title") or item.get("id") or "untitled"
        if is_note:
            header = f"## Note: {title}\n"
            body = item.get("content")
            mode = "note"
        else:
            header = f"## {title}\n"
            insights = [str(i).strip() for i in (item.get("insights") or []) if str(i).strip()]
            body = "\n".join(insights) if insights else item.get("full_text")
            mode = "insights" if insights else "full"
        if not isinstance(body, str) or not body.strip():
            continue

        gap = len(separator) if parts else 0
        room = budget - meta["total_chars"] - gap
        limit = "remaining grounding budget" if room <= FULL_TEXT_CAP else "per-item text limit"
        body_room = min(room, FULL_TEXT_CAP) - len(header)
        if body_room <= 0:
            limited["omitted", limit] += 1
            continue
        excerpt = body[:body_room]
        has_excerpt = bool(excerpt.strip())
        if len(body) > body_room:
            result = "shortened" if has_excerpt else "omitted"
            limited[result, limit] += 1
        if not has_excerpt:
            continue
        block = header + excerpt
        parts.append(block)
        meta["total_chars"] += gap + len(block)
        meta["notes" if is_note else "sources"].append(
            {"id": item.get("id"), "mode": mode, "chars": len(block)}
        )
    for (result, limit), count in limited.items():
        unit = "item" if count == 1 else "items"
        warnings.append(f"{count} selected {unit} {result} due to the {limit}")
    meta["warning"] = "; ".join(warnings)
    return separator.join(parts), meta
