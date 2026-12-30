# Car Radar robustness architecture (proposal, 2026-12-31)

Problem: pattern guards alone miss each new junk class; harder filters
lose real releases. Timo should not be post-crawl QA.

## Staged validation (instead of binary filter)
1. **Hard reject** only proven non-vehicles: software (FSD/Autopilot/OTA),
   chips/components/aftermarket, motorsport, auctions, company news.
   Each rule regression-tested + run against full catalogue (recall check:
   report real entries it would reject; must be 0 or explained).
2. **Semantic score** per new entry (0-100): model token verbatim in
   title/summary (+), brand is subject not comparison (+), official
   source (+), explicit release date/market (+), verb-phrase/generic
   model (-), single weak source (-), date = article/deadline (-).
3. **Confidence tiers**: >=70 publish; 40-69 **quarantine**
   (`data/quarantine.json`, not in app) until a second source or the
   daily check promotes it; <40 reject + blocklist fingerprint.
   Quarantine trades a few hours delay for uncertain entries against
   junk reaching users; official-source entries bypass quarantine.
4. **Recall measurement**: every crawl logs funnel counts (items in,
   rejected per rule, quarantined, published) in crawl-status.json;
   weekly sample of rejected/quarantined items audited for real losses.
   A rule rejecting >X% or any official-source item alerts.
5. **Dedupe semantically**: normalised brand+model+market+period,
   plus same-underlying-car aliases (descriptor/rumour/official name,
   transliterations). Same name, different generation/market/period
   stays separate but gets a disambiguating suffix (Cadillac XT5 CN
   2027 model year vs US next generation).
6. **Post-crawl audit before publish**: new entries checked against
   source text (vehicle? model in article? maker? date=release?
   duplicate?) by the daily check; only then presented as success.

## Tradeoffs
- Quarantine delays some real rumours; mitigated by official bypass
  and promotion on second source.
- Scoring needs calibration on labelled past junk/real entries;
  start conservative (only quarantine, never auto-delete by score).
- No LLM cost: rules + scores are deterministic; optional free LLM
  only for quarantined items if volume grows.
