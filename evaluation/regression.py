"""Offline manual-evaluation helper. Never imports runtime or calls an API."""
import argparse
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / "s2_baseline.json"
SUITES = ("smoke", "full", "schedule", "live")
LANGUAGES = {"zh-CN", "en-US", "ja-JP"}


def load_baseline():
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    validate(data)
    return data


def validate(data):
    if data["schema_version"] != 1:
        raise ValueError("Unsupported baseline schema")
    ids = set()
    for case in data["cases"]:
        if case["id"] in ids:
            raise ValueError("Duplicate case ID: " + case["id"])
        ids.add(case["id"])
        if case["language"] not in LANGUAGES or case["kind"] not in {"positive", "negative", "boundary"}:
            raise ValueError("Invalid case language or kind: " + case["id"])
        if not case["suites"] or set(case["suites"]) - set(SUITES):
            raise ValueError("Invalid suite: " + case["id"])
        for key in ("turns", "expected", "avoid"):
            if not isinstance(case[key], list) or not case[key] or not all(isinstance(v, str) and v.strip() for v in case[key]):
                raise ValueError("Invalid " + key + ": " + case["id"])
        if not case["baseline_observation"] or not case["provenance"]:
            raise ValueError("Missing case provenance: " + case["id"])
    if set(c["language"] for c in select(data, "smoke")) != LANGUAGES:
        raise ValueError("Smoke suite must cover all three languages")
    if any(not select(data, suite) for suite in SUITES):
        raise ValueError("Empty suite")
    for key, dims in (("core", "core_dimensions"), ("general", "general_dimensions")):
        scores = data["scores"][key]
        if set(scores) != LANGUAGES:
            raise ValueError("Incomplete baseline scores")
        for values in scores.values():
            if len(values) != len(data["scores"][dims]) or any(type(v) not in {int, float} or not 0 <= v <= 5 for v in values):
                raise ValueError("Invalid baseline score")


def select(data, suite):
    return [c for c in data["cases"] if suite in c["suites"]]


def new_record(data, suite):
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {
        "baseline_id": data["baseline_id"],
        "suite": suite,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "commit": commit,
        "model": None,
        "reasoning_effort": None,
        "retrieval_settings": None,
        "resource_version_or_commit": None,
        "source_snapshot_or_as_of": None,
        "user_timezone": None,
        "results": [{"case_id": c["id"], "language": c["language"],
                     "verdict": "not_run", "notes": "", "local_transcript_ref": None}
                    for c in select(data, suite)],
        "summary": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate")
    for cmd in ("plan", "new-run"):
        p = sub.add_parser(cmd)
        p.add_argument("--suite", choices=SUITES, default="smoke")
        if cmd == "new-run":
            p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_baseline()
    if args.command == "validate":
        print(f"Baseline valid: {data['baseline_id']}, {len(data['cases'])} cases.")
    elif args.command == "plan":
        chosen = select(data, args.suite)
        print(f"Suite {args.suite}: {len(chosen)} cases; {sum(len(c['turns']) for c in chosen)} turns.")
        for c in chosen:
            print(f"\n{c['id']} ({c['language']}, {c['kind']})")
            for i, turn in enumerate(c["turns"], 1):
                print(f"  R{i}: {turn}")
            print("  Evaluate: " + " | ".join(c["expected"]))
            print("  Avoid: " + " | ".join(c["avoid"]))
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(new_record(data, args.suite), f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"Created manual evaluation template: {args.output}")


if __name__ == "__main__":
    main()
