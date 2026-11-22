#!/usr/bin/env python3
"""Merge per-region scanner output into one scans/<date>/events.json.

Scanners write scans/<date>/<region>.json (legacy single-model runs, attributed
to "claude") or scans/<date>/<region>--<model>.json (multi-model runs, e.g.
bandung--qwen4-max.json). This merges them, drops duplicate ids (keeps the
higher score; scanned_with = winning model, also_found_by = every other finder),
sorts by score, and reports which region/model files are missing or broken.

    python .claude/skills/find-event/scripts/merge_scans.py scans/2026-11-14

Exit code 1 if no region file could be read.
"""
import json
import re
import sys
from pathlib import Path

REGIONS = ["bandung", "jabodetabek"]  # user: Bandung + Jakarta only
FILE_RE = re.compile(r"^(bandung|jabodetabek)(?:--([a-z0-9.\-]+))?\.json$")


def merge_event(old, new):
    finders = set(old.get("also_found_by") or []) | set(new.get("also_found_by") or [])
    finders.add(old.get("scanned_with") or "claude")
    finders.add(new.get("scanned_with") or "claude")
    keep, other = (new, old) if new.get("score", 0) > old.get("score", 0) else (old, new)
    keep = dict(keep)
    if not keep.get("prep") and other.get("prep"):
        keep["prep"] = other["prep"]
    keep["also_found_by"] = sorted(finders - {keep.get("scanned_with")})
    return keep


def main():
    folder = Path(sys.argv[1])
    events, sources, notes, meta = {}, [], [], {}
    found = {r: [] for r in REGIONS}
    files = sorted(folder.glob("*.json")) if folder.exists() else []
    for fp in files:
        m = FILE_RE.match(fp.name)
        if not m:
            continue
        region, model = m.group(1), m.group(2) or "claude"
        try:
            run = json.loads(fp.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            notes.append(f"{region}/{model}: broken JSON ({e})")
            continue
        found[region].append(model)
        for k in ("date", "home", "window"):
            meta.setdefault(k, run.get(k))
        if run.get("sources"):
            sources.append(f"{region}/{model}: {run['sources']}")
        if run.get("note"):
            notes.append(f"{region}/{model}: {run['note']}")
        for e in run.get("events", []):
            e.setdefault("region", region)
            e.setdefault("scanned_with", model)
            eid = e.get("id")
            events[eid] = merge_event(events[eid], e) if eid in events else e
    for r in REGIONS:
        if not found[r]:
            notes.append(f"{r}: no results file")
    if not meta:
        print("ERROR: no region file could be read. " + "; ".join(notes), file=sys.stderr)
        sys.exit(1)
    out = {
        "date": meta.get("date") or folder.name,
        "home": meta.get("home") or "Bandung",
        "window": meta.get("window") or {},
        "sources": " · ".join(sources),
        "note": " · ".join(notes),
        "events": sorted(events.values(), key=lambda e: -e.get("score", 0)),
    }
    (folder / "events.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    by = {r: sum(1 for e in out["events"] if e.get("region") == r) for r in REGIONS}
    models = sorted({e.get("scanned_with") or "claude" for e in out["events"]})
    by_model = {m: sum(1 for e in out["events"] if (e.get("scanned_with") or "claude") == m) for m in models}
    multi = sum(1 for e in out["events"] if e.get("also_found_by"))
    print(f"Merged {len(out['events'])} events: " + ", ".join(f"{r} {n}" for r, n in by.items()))
    print("Scanned with: " + ", ".join(f"{m} {n}" for m, n in by_model.items()) + f" · found by several models: {multi}")
    for n in notes:
        print("NOTE:", n)


if __name__ == "__main__":
    main()
