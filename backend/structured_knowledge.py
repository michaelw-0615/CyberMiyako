"""Optional audited narrative/relationship records, not a training corpus."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from entity_resolution import load_registry, norm, has

MAX_RECORDS = 6
MAX_CHARS = 7500
DOMAINS = {"fictional_canon", "public_activity"}
KINDS = {"character_profile", "scene", "relationship", "public_event"}


def validate(row, registry):
    if not isinstance(row, dict) or set(row) != {
            "id", "domain", "kind", "entities", "episode", "title", "observation",
            "interpretation", "sources", "reviewed_on"}:
        raise ValueError("invalid fields")
    if not isinstance(row["id"], str) or not re.fullmatch(r"[a-z0-9_-]{1,80}", row["id"]):
        raise ValueError("invalid id")
    if row["domain"] not in DOMAINS or row["kind"] not in KINDS:
        raise ValueError("invalid domain/kind")
    if ((row["kind"] in {"scene", "character_profile"} and row["domain"] != "fictional_canon")
            or (row["kind"] == "public_event" and row["domain"] != "public_activity")):
        raise ValueError("domain/kind mismatch")
    if not isinstance(row["entities"], list) or not row["entities"] or any(
            not isinstance(k, str) or k not in registry for k in row["entities"]):
        raise ValueError("unknown entity")
    if row["domain"] == "public_activity" and any(registry[k]["kind"] == "fictional_character" for k in row["entities"]):
        raise ValueError("fictional entity in public activity")
    if row["episode"] is not None and (type(row["episode"]) is not int or not 1 <= row["episode"] <= 999
                                         or row["domain"] != "fictional_canon"):
        raise ValueError("invalid episode")
    if row["kind"] == "scene" and row["episode"] is None:
        raise ValueError("scene requires episode")
    for k in ("title", "observation", "interpretation"):
        if not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > 1500:
            raise ValueError("invalid text")
    from datetime import date
    date.fromisoformat(row["reviewed_on"])
    if not isinstance(row["sources"], list) or not 1 <= len(row["sources"]) <= 4:
        raise ValueError("source required")
    for source in row["sources"]:
        if not isinstance(source, dict) or set(source) != {"url", "locator"}:
            raise ValueError("invalid source")
        p = urlsplit(source["url"])
        if (p.scheme != "https" or not p.hostname or p.username or p.password or
                not isinstance(source["locator"], str) or not source["locator"].strip()):
            raise ValueError("source URL and locator required")
    if len(json.dumps(row, ensure_ascii=False)) > 3500:
        raise ValueError("record too large")
    return row


def load_records(root, registry):
    rows, errors, seen = [], [], set()
    for path in sorted((Path(root) / "knowledge" / "structured").glob("*.json")):
        try:
            if path.stat().st_size > 500_000:
                raise ValueError("file too large")
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, list):
                raise ValueError("expected list")
        except (OSError, ValueError, TypeError) as exc:
            errors.append({"file": path.name, "error": str(exc)})
            continue
        for i, row in enumerate(data):
            try:
                validate(row, registry)
                if row["id"] in seen:
                    raise ValueError("duplicate id")
                seen.add(row["id"])
                rows.append(row)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                errors.append({"file": path.name, "index": i, "error": str(exc)})
    return rows, errors


def search_records(root, registry, plan):
    rows, errors = load_records(root, registry)
    named = set(plan["entities"])
    episode = plan.get("episode")
    fictional = "fictional" in plan["tasks"]
    hits = []
    for row in rows:
        overlap = named & set(row["entities"])
        if not overlap:
            continue
        if episode is not None and row["kind"] == "scene" and row["episode"] != episode:
            continue
        if fictional and row["domain"] != "fictional_canon":
            continue
        if not fictional and row["kind"] == "scene":
            continue
        hits.append((int(episode is not None and row["episode"] == episode), len(overlap), row))
    selected = []
    for _, _, row in sorted(hits, key=lambda r: (-r[0], -r[1], r[2]["id"])):
        if len(selected) >= MAX_RECORDS:
            break
        if len(json.dumps(selected + [row], ensure_ascii=False)) <= MAX_CHARS:
            selected.append(row)
    return selected, {"valid_records": len(rows), "invalid_records": len(errors), "selected_ids": [r["id"] for r in selected]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate structured knowledge without network access")
    parser.add_argument("command", choices=["validate"])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    registry, _ = load_registry(args.root)
    rows, errors = load_records(args.root, registry)
    print(json.dumps({"valid": len(rows), "errors": errors}, ensure_ascii=False, indent=2))
    raise SystemExit(bool(errors))
