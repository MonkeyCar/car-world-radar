#!/usr/bin/env python3
"""Car Radar health check — is the daily crawl alive and sane?

Operations step 2026-12-28. Reads only the committed data files, so it
works in three places:
- in the crawl workflow right after the crawler (a FAIL there blocks
  the data commit and triggers the failure-issue step),
- locally / from Muse against the repo checkout,
- against the live site data (download data/*.json first), which is
  how a *missed* scheduled run is detected — a workflow that never
  starts cannot alert about itself.

Checks:
- FAIL: releases.json generatedAt older than --max-age-hours
  (default 36h: daily crawl + GitHub's schedule delay), entry count
  below --min-entries, duplicate ids, demo entries in live data,
  or more than half of the enabled feeds failed in the last run.
- WARN: crawl-status.json missing/stale, chronic feed failures
  (>=3 runs) or chronic empty feeds (>=7 runs), exchange rates
  older than 7 days (ECB publishes on business days only), or
  quarantine entries awaiting verification (check first, then
  live; never a FAIL, pending review must not block publishing).

Exit code 0 = OK/WARN, 1 = FAIL. Stdlib only.
Usage: python3 backend/healthcheck.py [--data-dir data]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def check(data_dir: Path, max_age_hours: float = 36.0,
          min_entries: int = 20,
          now: datetime | None = None) -> tuple[list[str], list[str]]:
    """Returns (failures, warnings)."""
    now = now or datetime.now(timezone.utc)
    failures: list[str] = []
    warnings: list[str] = []

    releases_path = data_dir / "releases.json"
    try:
        data = json.loads(releases_path.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"data/releases.json unreadable: {e}"], warnings
    releases = data.get("releases", [])
    generated = _parse_ts(data.get("generatedAt"))
    if generated is None:
        failures.append("releases.json has no parseable generatedAt")
    else:
        age_h = (now - generated).total_seconds() / 3600
        if age_h > max_age_hours:
            failures.append(
                f"generatedAt is {age_h:.1f}h old "
                f"(limit {max_age_hours:.0f}h) — crawl missed or broken?")
    if len(releases) < min_entries:
        failures.append(f"only {len(releases)} entries "
                        f"(minimum {min_entries})")
    ids = [r.get("id") for r in releases]
    if len(ids) != len(set(ids)):
        failures.append("duplicate entry ids in releases.json")
    if any(r.get("isDemo") for r in releases):
        failures.append("demo entries present in live data")

    status_path = data_dir / "crawl-status.json"
    if not status_path.exists():
        warnings.append("data/crawl-status.json missing "
                        "(written by the crawler since 2026-12-28; "
                        "appears after the next crawl with the new "
                        "workflow file)")
    else:
        try:
            status = json.loads(status_path.read_text(encoding="utf-8"))
        except Exception as e:
            failures.append(f"data/crawl-status.json unreadable: {e}")
            status = {}
        last_run = _parse_ts(status.get("lastRunAt"))
        if last_run is not None:
            age_h = (now - last_run).total_seconds() / 3600
            if age_h > max_age_hours:
                failures.append(
                    f"last crawl run {age_h:.1f}h ago "
                    f"(limit {max_age_hours:.0f}h)")
        enabled = status.get("feedsEnabled") or 0
        failed = status.get("feedsFailed") or []
        if enabled and len(failed) > enabled / 2:
            failures.append(
                f"{len(failed)}/{enabled} feeds failed in the last run")
        for feed in status.get("chronicFailures") or []:
            warnings.append(
                f"feed failing {feed['consecutiveFailures']} runs in a "
                f"row: {feed['label']} ({feed.get('error')})")
        for feed in status.get("chronicEmpty") or []:
            warnings.append(
                f"feed empty {feed['consecutiveEmpty']} runs in a row: "
                f"{feed['label']}")
        pending = status.get("quarantinePending") or 0
        if pending:
            warnings.append(
                f"{pending} quarantine entr"
                f"{'y' if pending == 1 else 'ies'} awaiting "
                "verification (backend/promote_quarantine.py list)")

    rates_path = data_dir / "rates.json"
    if rates_path.exists():
        try:
            rates = json.loads(rates_path.read_text(encoding="utf-8"))
            rate_date = datetime.fromisoformat(rates["date"]).date()
            if (now.date() - rate_date).days > 7:
                warnings.append(
                    f"exchange rates dated {rates['date']} "
                    "(>7 days; is data/rates.json committed by the "
                    "workflow?)")
        except Exception as e:
            warnings.append(f"data/rates.json unreadable: {e}")
    return failures, warnings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent.parent
    ap.add_argument("--data-dir", default=str(root / "data"))
    ap.add_argument("--max-age-hours", type=float, default=36.0)
    ap.add_argument("--min-entries", type=int, default=20)
    args = ap.parse_args()
    failures, warnings = check(Path(args.data_dir), args.max_age_hours,
                               args.min_entries)
    for warning in warnings:
        print(f"WARN: {warning}")
    for failure in failures:
        print(f"FAIL: {failure}")
    if failures:
        print(f"Health check FAILED ({len(failures)} failure(s), "
              f"{len(warnings)} warning(s)).")
        return 1
    print(f"Health check OK ({len(warnings)} warning(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
