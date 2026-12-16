"""Resolve configured search names, not claims of real identity or nickname use."""
import json
import logging
from pathlib import Path
import re
import unicodedata

LOG = logging.getLogger(__name__)


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold()


def has(text, term):
    term = norm(term)
    if term.isascii() and term.replace(" ", "").isalnum():
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text))
    return term in text


def load_registry(root):
    """Checked-in defaults plus additive, validated local overrides.

    A malformed optional file cannot prevent startup. Local files are never
    rewritten. Keys/canonical names of existing entities cannot be redefined.
    """
    folder = Path(root) / "knowledge"
    defaults = folder / "entity_aliases.defaults.json"
    registry = json.loads(defaults.read_text(encoding="utf-8-sig"))
    diagnostics = [{"file": defaults.name, "status": "loaded", "entities": len(registry)}]
    for path in (folder / "alias.json", folder / "entity_aliases.json"):
        if not path.is_file():
            diagnostics.append({"file": path.name, "status": "absent"})
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("Expected an entity object")
            additions = {}
            for key, item in data.items():
                if not isinstance(item, dict) or not isinstance(key, str) or not key:
                    raise ValueError("Invalid entity entry")
                old = registry.get(key)
                canonical = item.get("canonical", old["canonical"] if old else None)
                kind = item.get("kind", old["kind"] if old else None)
                aliases = item.get("aliases", [])
                if (not isinstance(canonical, str) or not canonical.strip() or
                        kind not in {"public_entity", "fictional_character", "work"} or
                        not isinstance(aliases, list) or
                        any(not isinstance(a, str) or not a.strip() or len(a) > 200 for a in aliases)):
                    raise ValueError("Invalid entity fields")
                if old and (norm(canonical) != norm(old["canonical"]) or kind != old["kind"]):
                    raise ValueError("Cannot redefine a built-in entity")
                additions[key] = {"canonical": canonical, "kind": kind,
                                  "aliases": list(dict.fromkeys((old["aliases"] if old else []) + aliases)),
                                  "provenance": "Local registry configuration; not independent factual evidence"}
            registry.update(additions)
            diagnostics.append({"file": path.name, "status": "loaded", "entities": len(additions)})
        except (OSError, ValueError, TypeError, KeyError) as exc:
            diagnostics.append({"file": path.name, "status": "invalid", "error": type(exc).__name__})
            LOG.warning("Alias registry ignored: file=%s error=%s", path.name, type(exc).__name__)
    return registry, diagnostics


def resolve(query, registry):
    """Return exact configured matches and surface ambiguity instead of guessing."""
    q = norm(query)
    matches = {}
    for key, item in registry.items():
        for alias in dict.fromkeys([item["canonical"], *item["aliases"]]):
            if has(q, alias):
                matches.setdefault(norm(alias), []).append((key, alias))
    # A shorter name inside a longer known name need not create a second entity.
    selected = {}
    ambiguous = []
    for alias, candidates in sorted(matches.items(), key=lambda x: -len(x[0])):
        # Suppress a short alias only when every occurrence is covered by a
        # longer matched name; preserve separate mentions of that short name.
        spans = [(m.start(), m.end()) for m in re.finditer(re.escape(alias), q)]
        if spans and all(any(start <= a and b <= end for start, end in selected)
                         for a, b in spans):
            continue
        keys = sorted({key for key, _ in candidates})
        if len(keys) != 1:
            ambiguous.append({"alias": alias, "candidates": keys})
            continue
        for span in spans:
            selected[span] = (keys[0], candidates[0][1])
    resolved = {}
    for key, alias in selected.values():
        item = registry[key]
        entry = resolved.setdefault(key, {"entity_id": key, "canonical": item["canonical"],
                                          "kind": item["kind"], "matched_aliases": []})
        if alias not in entry["matched_aliases"]:
            entry["matched_aliases"].append(alias)
    return list(resolved.values()), ambiguous
