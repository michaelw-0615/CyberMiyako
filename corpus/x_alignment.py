"""Offline aggregate analysis, never a model training or raw prompt export."""
import hashlib
import json
import os
import re
import statistics
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

URL = re.compile(r"https?://\S+", re.I)
MENTION = re.compile(r"(?<!\w)@[A-Za-z0-9_]+")
CUES = {
    "exclamation": r"[!！]",
    "question": r"[?？]",
    "ellipsis": r"[…‥]|\.{3,}",
    "laugh_marker": r"（笑）|\(笑\)|(?<![A-Za-z])w{2,}|[笑🤣😂]",
    "line_break": r"\n",
    "expressive_symbol": r"[\U0001F300-\U0001FAFF]",
    "mixed_punctuation": r"[!！][?？]|[?？][!！]",
}
TOPICS = {
    "announcement_like": r"告知|お知らせ|配信予定|開催|予約|発売",
    "creative_like": r"漫画|イラスト|原稿|作画|創作|描[くい]",
    "daily_like": r"おはよう|おやすみ|ご飯|寝[るた]|今日|食べ",
    "performance_like": r"ライブ|演奏|練習|リハ|バンド",
}
MIN_PROFILE_POSTS = 50


def select_rows(db, eligible_rows, source_id):
    """Apply source scope after the unchanged D1 eligibility gate."""
    ids = {r[0] for r in db.execute(
        "SELECT id FROM documents WHERE source_id=? AND kind='post'", (source_id,))}
    return [r for r in eligible_rows if r["id"] in ids and r["platform"] == "x"]


def clean(text):
    return MENTION.sub("", URL.sub("", unicodedata.normalize("NFC", text))).strip()


def identity(text):
    return hashlib.sha256(re.sub(r"\s+", "", clean(text)).encode("utf-8")).hexdigest()


def metrics(texts):
    n = len(texts)
    hits = {key: sum(bool(re.search(pattern, t)) for t in texts)
            for key, pattern in CUES.items()}
    return {"posts": n,
            "median_chars": round(statistics.median(map(len, texts))) if n else 0,
            "rates": {key: round(count/n, 4) if n else 0 for key, count in hits.items()}}


def analyze(db, development, holdout, source_id):
    dev = select_rows(db, development, source_id)
    held = select_rows(db, holdout, source_id)
    held_hashes = {identity(r["text"]) for r in held}
    seen = set()
    groups = defaultdict(list)
    years = defaultdict(list)
    topics = defaultdict(list)
    tokens = Counter()
    texts = []
    counts = Counter()
    for row in dev:
        t = clean(row["text"])
        key = identity(row["text"])
        if not t or key in held_hashes or key in seen:
            counts["excluded"] += 1
            continue
        seen.add(key)
        texts.append(t)
        meta = db.execute("SELECT metadata FROM documents WHERE id=?", (row["id"],)).fetchone()
        refs = json.loads(meta[0]).get("references") or []
        kinds = {r.get("type") for r in refs if isinstance(r, dict)}
        context = "reply" if "replied_to" in kinds else "quote" if "quoted" in kinds else "original"
        groups[context].append(t)
        years[(row["published_at"] or "unknown")[:4]].append(t)
        for topic, pattern in TOPICS.items():
            if re.search(pattern, t):
                topics[topic].append(t)
        # Japanese character bigrams are a lexical proxy, not morphological words.
        for run in re.findall(r"[\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff]+", t):
            tokens.update(set(run[i:i+2] for i in range(len(run)-1)))
    aggregate = metrics(texts)
    report = {"schema": 1, "source": source_id, "development_input": len(dev),
              "holdout_input": len(held), "excluded": counts["excluded"],
              "features": aggregate, "contexts": {k: metrics(v) for k,v in sorted(groups.items())},
              "topics_heuristic": {k: metrics(v) for k,v in sorted(topics.items())},
              "years": {k: metrics(v) for k,v in sorted(years.items())},
              "lexical_bigrams_document_frequency": tokens.most_common(50)}
    # Only finite aggregate numbers are shared with the optional runtime adapter.
    profile = {"schema": 1, "features": aggregate,
               "contexts": {k: metrics(v) for k,v in sorted(groups.items()) if len(v)>=20}}
    return report, profile


def write_json(path, value, replace=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not replace:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
        return
    # Atomic replace avoids partially read runtime files.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".x-profile-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
