# Car Radar robustness architecture (implemented 2026-12-31)

Problem: pattern guards alone miss each new junk class; harder filters
lose real releases. Timo should not be post-crawl QA.
Decision (Timo, 2026-12-31): **check first, then live.**

## Staged validation (instead of binary filter)
1. **Hard reject** only proven non-vehicles: software (FSD/Autopilot/OTA),
   chips/components/aftermarket, motorsport, auctions, company news
   (`rejection_reason()` in `backend/crawler.py`, regression-tested).
2. **Semantic score** per new entry, 0-100 (`score_new_entry()`):
   model verbatim in title/summary (+), brand is subject (+),
   official source (+), explicit date/market (+), specs/show (+);
   verb-phrase/generic model (-), unnamed model (-), rumour wording
   (-), TBA date (-), date = article date (-), single news source (-).
   Non-Latin sources are not penalised for transliterated model names
   (パジェロ -> Pajero). Every published/quarantined entry carries
   `confidenceScore` + `scoreReasons` for audit.
3. **Confidence tiers** (`partition_new_entries()` in the crawler):
   - official sources (oem/social registry entries) **bypass**
     quarantine, as do twins of already-live entries (updates/delays
     to a verified release);
   - score >= 70 publishes immediately;
   - score < 70 waits in **`data/quarantine.json`** (not in the app;
     tier `uncertain` 40-69, `low` <40) until a second, different
     source reports the same release (auto-promotion on the next
     crawl) or the daily check promotes it;
   - score alone never deletes: even `low` entries are quarantined
     for a verdict, so recall is preserved.
   Entries live before 2026-12-31 are grandfathered, never demoted.
4. **Promotion/rejection** (`backend/promote_quarantine.py`): the
   daily check lists pending entries, verifies each against its
   source (vehicle? model in article? maker? date = release?
   duplicate?), then `promote <ids>` or `reject <ids> --reason ...`.
   Both are **data-only** changes (`data/releases.json`,
   `data/quarantine.json`, plus `backend/blocklist.json` on reject)
   -- no code change per promotion. Gate-failing entries stay
   quarantined and are reported, never silently published/dropped.
5. **Crawl-completion signal**: `data/crawl-status.json` carries
   `generatedAt` (moves on every successful crawl, even a quiet one),
   `newQuarantine`, `quarantinePending`, `quarantineIds` and the full
   `funnel` counts, so a watcher/daily check can tell "crawl done,
   N entries awaiting verification" without Actions logs. The
   health check WARNs (never FAILs) while quarantine is pending.
   Note: the workflow commit step must add `data/quarantine.json`
   (see `docs/crawl.yml.proposed`), or pending entries are lost
   between runs.
6. **Recall measurement**: funnel counts per crawl (candidates,
   published, quarantined, promoted, hard-rejected) in
   crawl-status.json; the daily check's promote/reject verdicts are
   the labelled sample. Calibration on the 150 live entries at
   ship time: 120 would publish directly, 30 would quarantine
   (incl. 4 "Unknown model" and editorial renames) -- delayed for a
   check, not lost.
7. **Dedupe semantically**: normalised brand+model+market+period,
   plus same-underlying-car aliases. Same name, different
   generation/market/period stays separate with a disambiguating
   suffix (Cadillac XT5 CN 2027 model year vs US next generation).

## Tradeoffs
- Quarantine delays some real rumours until the next check/second
  source; mitigated by the official bypass.
- No LLM cost: rules + scores are deterministic; optional free LLM
  only for quarantined items if volume grows.
