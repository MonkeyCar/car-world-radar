# Car Radar — Roadmap to a trustworthy global release radar

Status 2026-12-28: public beta live (https://monkeycar.github.io/car-world-radar/),
**58 real entries** after the 2026-12-28 crawl review (76 raw, 18 junk/
duplicates removed + blocklisted), **166 enabled feeds** (33 OEM press,
62 YouTube social, 71 multilingual news), daily crawler, no LLM costs,
182 backend tests. Steps 1–6 done; step 6's workflow changes wait on
Timo copying `docs/crawl.yml.proposed` over `.github/workflows/crawl.yml`.

| Date | Step | Outcome |
|---|---|---|
| 2026-12-26 | First global crawl review | ✅ Done — new entries checked, false positives removed + blocklisted |
| 2026-12-26 (planned 12-27) | 1. Quality gate | ✅ Done — blocklist in crawler, duplicate merging across sources, confidence level (confirmed/likely/rumour) |
| 2026-12-26 (planned 12-28) | 2. Event type + market | ✅ Done — release kind (world/market premiere, show car) + market field, event phase (premiere/launch/deliveries), UI badges/filter |
| 2026-12-26 (planned 12-29) | 3. Detail enrichment + press images | ✅ Done — rule-based specs/highlights extraction, press images only from OEM/YouTube feeds with attribution (no news-photo hotlinking) |
| 2026-12-26 (planned 12-30) | 4. Demo data out, beta check | ✅ Done — 14 demo entries removed to a test fixture, 14 real entries remain, beta checklist verified locally |
| 2026-12-27 | 5. Source gaps | ✅ Done — 166 feeds (Stellantis/UK/US gaps closed, Motor1/Carscoops/electrive EN added), show calendar, UI_V2, settings/currency/archive |
| 2026-12-28 | 6. Operations | ✅ Done in code — feed-health streaks + `data/crawl-status.json`, `backend/healthcheck.py`, quality gate after crawl, failure-issue step and persistent `backend/.cache` via actions/cache all prepared in `docs/crawl.yml.proposed` (Timo copies it over; until then no persistent state/alerting). All 8 runs 25.–28.12. succeeded; scheduled delay 3.6–6.5 h. Feed check: Autoblog Argentina disabled (browser-UA only), Foro Coches Eléctricos enabled, JLR empty upstream, YouTube 503 from research network (streaks will tell from Actions) |
| 2026-12-29 | 7. Product packaging | ✅ Decision pack in `docs/PACKAGING.md` — favourites verified live (EN/DE, both themes, 360/390 px), notifications options A–E with costs (recommendation: local on-open reminder, no server), Capacitor/Android/iOS path vs. PWA, legal checklist; open decisions for Timo: notifications variant, brand-following + archived favourites, store path, imprint/privacy |

Each step reports back to Timo in chat the same morning; code changes are
pushed to this repo after tests pass. Workflow files under `.github/` cannot
be written by the Muse GitHub App — Timo adds those manually when a step
prepares them.
