#!/usr/bin/env python3
"""Review data/quarantine.json: promote verified entries, reject junk.

Timo 2026-12-31 (check first, then live): uncertain new crawl
entries wait in data/quarantine.json instead of reaching the app.
The daily crawl check reads each pending entry against its source,
then runs one of:

    python3 backend/promote_quarantine.py list
    python3 backend/promote_quarantine.py promote crawl-abc123 [...]
    python3 backend/promote_quarantine.py promote --all
    python3 backend/promote_quarantine.py reject crawl-abc123 \\
        --reason "software rollout, not a model"

Promotion/rejection is data-only (data/releases.json,
data/quarantine.json, backend/blocklist.json on reject) -- no code
change, so the resulting push needs no code approval beyond the
usual data push. Promoted entries keep their confidenceScore and
gain promotedAt/promotedBy; entries failing the quality gate stay
quarantined and are reported. Rejected ids are appended to the
blocklist so the next crawl does not re-quarantine them.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import crawler  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _load(path: Path, default: dict) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) \
        if path.exists() else default


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=("list", "promote", "reject"))
    ap.add_argument("ids", nargs="*", help="quarantine entry ids")
    ap.add_argument("--all", action="store_true",
                    help="promote every pending entry (promote only)")
    ap.add_argument("--reason", default="rejected in quarantine review",
                    help="blocklist reason (reject only)")
    ap.add_argument("--releases", default=str(ROOT / "data" / "releases.json"))
    ap.add_argument("--quarantine",
                    default=str(ROOT / "data" / "quarantine.json"))
    ap.add_argument("--blocklist",
                    default=str(ROOT / "backend" / "blocklist.json"))
    ap.add_argument("--sources",
                    default=str(ROOT / "backend" / "sources.json"))
    args = ap.parse_args()

    quarantine_path = Path(args.quarantine)
    quarantine = crawler.load_quarantine(quarantine_path)
    pending = quarantine.get("entries", [])

    if args.command == "list":
        if not pending:
            print("Quarantine empty: nothing awaiting verification.")
            return 0
        for e in pending:
            q = e.get("quarantine") or {}
            print(f"{e['id']}  score={q.get('score')} "
                  f"tier={q.get('tier')}  {e.get('brand')} "
                  f"{e.get('model')}  "
                  f"{(e.get('releaseDate') or {}).get('label') or ''}")
            print(f"    source: {(e.get('source') or {}).get('name')} "
                  f"{(e.get('source') or {}).get('url')}")
            print(f"    reasons: {', '.join(q.get('reasons') or [])}")
            original = (e.get("description") or {}).get("original", "")
            print(f"    original: {original[:240]}")
        print(f"{len(pending)} pending.")
        return 0

    if args.command == "promote":
        if not args.all and not args.ids:
            ap.error("promote needs entry ids or --all")
        releases_path = Path(args.releases)
        releases = _load(releases_path,
                         {"schemaVersion": 1, "releases": []})
        sources = _load(Path(args.sources), {"sources": []})["sources"]
        merged, remaining, report = crawler.promote_quarantine(
            releases, quarantine,
            ids=None if args.all else args.ids,
            blocked_ids=crawler.load_blocklist(Path(args.blocklist)),
            sources=sources)
        _write(releases_path, merged)
        _write(quarantine_path, remaining)
        for entry_id in report["promoted"]:
            print(f"promoted {entry_id}")
        for entry_id, violations in report["skipped"].items():
            print(f"skipped {entry_id}: {', '.join(violations)}")
        print(f"{len(report['promoted'])} promoted, "
              f"{len(remaining['entries'])} still pending, "
              f"{len(merged['releases'])} live entries.")
        return 0 if not report["skipped"] else 1

    # reject
    if not args.ids:
        ap.error("reject needs entry ids")
    remaining, rejected = crawler.reject_quarantine(quarantine, args.ids)
    _write(quarantine_path, remaining)
    blocklist_path = Path(args.blocklist)
    blocklist = _load(blocklist_path, {"blocked": []})
    known = {b["id"] if isinstance(b, dict) else b
             for b in blocklist.get("blocked", [])}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for entry in rejected:
        print(f"rejected {entry['id']} "
              f"({entry.get('brand')} {entry.get('model')})")
        if entry["id"] not in known:
            blocklist.setdefault("blocked", []).append(
                {"id": entry["id"], "reason": args.reason,
                 "removedAt": today})
    _write(blocklist_path, blocklist)
    missing = set(args.ids) - {e["id"] for e in rejected}
    for entry_id in sorted(missing):
        print(f"skipped {entry_id}: not-in-quarantine")
    print(f"{len(rejected)} rejected + blocklisted, "
          f"{len(remaining['entries'])} still pending.")
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
