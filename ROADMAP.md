# Car World Radar — Roadmap to a trustworthy global release radar

Status 2026-12-26: public beta live (https://monkeycar.github.io/car-world-radar/),
**14 real entries** (demo data removed 2026-12-26, kept only as
`backend/tests/fixtures/demo_releases.json`), 89 verified feeds
(13 OEM press, 32 YouTube social, 44 multilingual news), 175 OEM brands
in the registry, 136 brand logo files, daily crawler, no LLM costs.
Steps 1–4 were pulled forward and completed on 2026-12-26.

| Date | Step | Outcome |
|---|---|---|
| 2026-12-26 | First global crawl review | ✅ Done — new entries checked, false positives removed + blocklisted |
| 2026-12-26 (planned 12-27) | 1. Quality gate | ✅ Done — blocklist in crawler, duplicate merging across sources, confidence level (confirmed/likely/rumour) |
| 2026-12-26 (planned 12-28) | 2. Event type + market | ✅ Done — release kind (world/market premiere, show car) + market field, event phase (premiere/launch/deliveries), UI badges/filter |
| 2026-12-26 (planned 12-29) | 3. Detail enrichment + press images | ✅ Done — rule-based specs/highlights extraction, press images only from OEM/YouTube feeds with attribution (no news-photo hotlinking) |
| 2026-12-26 (planned 12-30) | 4. Demo data out, beta check | ✅ Done — 14 demo entries removed to a test fixture, 14 real entries remain, beta checklist verified locally |
| 2026-12-27 | 5. Source gaps | Re-probe 403 press portals, more Chinese/regional sources, social-channel gaps |
| 2026-12-28 | 6. Operations | Crawl failure/missed-run alerting, persistent crawler state in Actions |
| 2026-12-29 | 7. Product packaging | Favourites + notifications concept, Android/iOS (Capacitor) path, legal/privacy checklist |

Each step reports back to Timo in chat the same morning; code changes are
pushed to this repo after tests pass. Workflow files under `.github/` cannot
be written by the Muse GitHub App — Timo adds those manually when a step
prepares them.
