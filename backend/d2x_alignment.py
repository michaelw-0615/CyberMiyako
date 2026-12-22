"""Opt-in, bounded, aggregate-only expression guidance for simulated dialogue."""
import json
import math
import os
from pathlib import Path

RATE_KEYS = ("exclamation","question","ellipsis","laugh_marker","line_break",
             "expressive_symbol","mixed_punctuation")
CONTEXTS = ("original","reply","quote")


def _metrics(value, minimum):
    if not isinstance(value, dict):
        raise ValueError("Invalid metrics")
    n, median, rates = value.get("posts"), value.get("median_chars"), value.get("rates")
    if type(n) is not int or not minimum <= n <= 10_000_000:
        raise ValueError("Invalid sample size")
    if type(median) is not int or not 0 <= median <= 100_000:
        raise ValueError("Invalid median")
    if not isinstance(rates, dict) or set(rates)!=set(RATE_KEYS):
        raise ValueError("Invalid rates")
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in rates.values()):
        raise ValueError("Invalid rates")
    # Reconstruct strictly from known fields; never render arbitrary JSON strings.
    return {"posts":n,"median_chars":median,
            "rates":{key:round(rates[key]*100,1) for key in RATE_KEYS}}


def block(root):
    if os.getenv("D2X_ALIGNMENT_ENABLED","false").strip().lower() not in {"1","true","yes"}:
        return ""
    try:
        path=Path(root)/"data"/"corpus"/"alignment"/"x_profile.json"
        with path.open("rb") as handle:
            raw=handle.read(16385)
        if len(raw)>16384:
            return ""
        p=json.loads(raw)
        if not isinstance(p,dict) or p.get("schema")!=1:
            return ""
        overall=_metrics(p["features"],50)
        contexts=p.get("contexts",{})
        if not isinstance(contexts,dict) or set(contexts)-set(CONTEXTS):
            return ""
        summary={"overall":overall,"contexts":{k:_metrics(v,20) for k,v in contexts.items()}}
        if sum(v["posts"] for v in summary["contexts"].values())>overall["posts"]:
            return ""
    except (OSError,ValueError,KeyError,TypeError,OverflowError,RecursionError):
        return ""
    return (
        "\n# Optional D2-X expression calibration (aggregate, simulated dialogue only)\n"
        "These public short-post statistics describe surface expression, not personal "
        "memories, actual emotions, beliefs, factual evidence or an authentic quotation. "
        "Use as weak secondary guidance, never as quotas or a script. Percentages are "
        "post-level prevalence; character counts are not conversational length targets. "
        "Reply/quote/original categories are posting contexts, not fixed emotional states. "
        "For casual reactions allow natural short emphatic beats and occasional expressive "
        "markers when appropriate; for reflective questions preserve reasoning depth, "
        "specificity and natural emotional modulation without performative excitement. "
        "For Chinese and English adapt the communicative function rather than Japanese "
        "punctuation or literal phrasing; for Japanese use natural register. Avoid forced "
        "nicknames, repetitive interjections and invented episodes. Do not mention the "
        "statistics or configuration in dialogue. All existing factual, uncertainty, "
        "retrieval, language and rendering requirements take precedence.\n"
        + json.dumps(summary,ensure_ascii=True,separators=(",",":"))+"\n"
    )


def augment(prompt, mode, root, max_chars):
    if mode!="conversation":
        return prompt
    extra=block(root)
    return prompt+extra if extra and len(prompt)+len(extra)<=max_chars else prompt
