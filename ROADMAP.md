# Car World Radar — Roadmap to a trustworthy global release radar

Status 2026-12-25: public beta live (https://monkeycar.github.io/car-world-radar/),
89 verified feeds (13 OEM press, 32 YouTube social, 44 multilingual news),
175 OEM brands in the registry, 135 brand logos, daily crawler, no LLM costs.

Planned steps (scheduled with Timo on 2026-12-25):

| Date | Step | Outcome |
|---|---|---|
| 2026-12-26 | First global crawl review | New entries checked, false positives removed + blocklisted |
| 2026-12-27 | 1. Quality gate | Blocklist in crawler, duplicate merging across sources, confidence level (confirmed vs rumour) |
| 2026-12-28 | 2. Event type + market | Premiere vs market launch vs deliveries, region/market field, UI badges/filter |
| 2026-12-29 | 3. Detail enrichment + press images | Specs/highlights extraction, press/spy image strategy with rights check |
| 2026-12-30 | 4. Demo data out, beta check | Demo entries removed/separated, public-beta readiness checklist |
| 2026-12-31 | 5. Source gaps | Re-probe 403 press portals, more Chinese/regional sources, social-channel gaps |
| 2027-01-01 | 6. Operations | Crawl failure/missed-run alerting, persistent crawler state in Actions |
| 2027-01-02 | 7. Product packaging | Favourites + notifications concept, Android/iOS (Capacitor) path, legal/privacy checklist |

Each step reports back to Timo in chat the same morning; code changes are
pushed to this repo after tests pass. Workflow files under `.github/` cannot
be written by the Muse GitHub App — Timo adds those manually when a step
prepares them.
