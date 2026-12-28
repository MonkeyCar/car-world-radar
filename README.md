# Car Radar 🚗📡

**Upcoming car releases worldwide** — like IMDb's "coming soon", but for cars.
European, Japanese, South Korean and American brands, especially Chinese
manufacturers, and makers from less typical car countries (Vietnam, Turkey,
India, Iran, Malaysia, UAE, …).

> **Status (2026-12-26, public beta):** `data/releases.json` contains
> **14 real entries** — every one `isDemo: false` with a source link,
> EN/DE description, confidence level and event phase. The former demo
> entries were removed on 2026-12-26 and survive only as a test fixture
> (`backend/tests/fixtures/demo_releases.json`). > Coverage: **180 verified
> feeds + 8 HTML/JSON press adapters** enabled (33 OEM press portals,
> 62 official YouTube channels, 85 multilingual news sources incl.
> Gasgoo 盖世汽车 zh; adapters: FAW-VW, BMW Brilliance, Beijing Benz,
> GAC Toyota, Dongfeng Honda, SAIC-GM, Mercedes-Benz, Porsche press) and **186
> brands** in the registry.
> Features: release-kind badges (world/market premiere, show car),
> confidence (confirmed/likely/rumour), event phase
> (premiere/deliveries/…), derivative marking (police/L/performance/
> facelift/…), announced-but-undated ("date TBA") entries, rule-based
> spec extraction, press-image pipeline (OEM/YouTube only, resized
> server-side to max 1200px) and server-side EN/DE translations.

## Architecture

```
┌──────────────────────────── server-side (GitHub Actions, 1×/day) ───────────────────────────┐
│  OEM press portals + auto news/blogs   (backend/sources.json — curated registry)            │
│            │  RSS/Atom only, conditional requests (ETag), polite pacing, keyword filter     │
│            ▼                                                                                 │
│  backend/crawler.py ──► backend/date_normalizer.py (rule-based, 15 languages, zero tokens)         │
│            │                     └─► backend/llm_fallback.py (optional, OFF by default,      │
│            │                          free/local model, cached, unresolvable snippets only)│
│            ▼  merge (manual entries preserved, dedupe by hash, backend/blocklist.json applied)  │
│  data/releases.json  ──committed only when changed──►  GitHub repo                          │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
                                     │ static hosting (GitHub Pages)
                                     ▼
┌──────────────────────────── client (web / PWA / later native) ──────────────────────────────┐
│  index.html + styles.css + app.js — deliberately dumb: fetches data/releases.json, renders. │
│  NO AI, NO crawling, NO user-triggered data collection.                                      │
│  Tabs: Timeline · Calendar · Archive (sticky bottom bar); Settings via header gear                                    │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

Key principle: **all data collection is server-side and low-frequency**
(daily crawl, conditional requests, hash dedupe). Users can never trigger a
crawler or an LLM from the frontend, so cost/abuse stays bounded.

## Features

- **Timeline** — vertical list grouped by release day; header shows date +
  ISO calendar week (vague dates show their full period). Each entry:
  real manufacturer logo, model, image (fallback chain: press/spy photo →
  brand logo on a dark "radar stage" → initials). Badges show release
  kind (🌐 world premiere / market flag / Concept car), event phase and
  confidence (confirmed/likely/rumour). Brand + country filters
  (country narrows the
  brand list). Tap an entry for details.
- **Calendar** — month grid; release days show manufacturer logo/initial
  badges; tapping jumps to the Timeline entry, scrolls it into view and
  highlights it. Same filters as Timeline. Vague dates sit on the first day
  of their period.
- **Archive** — releases whose release month has passed, newest month
  first, last 12 months only; Timeline/Calendar start at the current month.
  Entries added in the last 7 days carry a pulsing dot + "Just added" chip;
  tapping the "new in the last 7 days" counter filters the Timeline to them.
- **Settings** (gear in the header, back button to close) — language
  (English default / Deutsch), dark (default) / light theme, currency
  (EUR/USD/CNY/JPY; detail prices show source currency plus converted
  settings currency in parentheses, rates in `data/rates.json` fetched
  server-side from ECB via frankfurter.app with a dated fallback),
  home-market placeholder, notifications placeholder, about & data sources.
- **Detail sheet** — vehicle type, drivetrain (BEV/ICE/hybrid/REEV…), seats,
  PS/kW, range, dimensions, price, highlights (AI, Level 3, …), source link.
  Missing info → *"No further information known yet."*
- **PWA** — installable, offline app shell, network-first data.

## Data schema (`data/releases.json`)

```jsonc
{
  "schemaVersion": 1,
  "generatedAt": "2026-12-24T00:00:00Z",
  "releases": [{
    "id": "crawl-1c8a48107cae",          // stable, unique
    "brand": "Audi",
    "brandCountry": "Germany",           // country of origin of the brand
    "model": "Nuvolari",
    "releaseDate": {                     // normalized, see below
      "start": "2027-01-15", "end": "2027-01-15",
      "precision": "day",                // day|month|season|quarter|half|part_of_year|year|tba
      "label": "15 January 2027",        // canonical English label
      "originalText": "15 January 2027"  // as announced (any language)
    },
    "imageUrl": "assets/photos/crawl-….jpg", // localised+resized press photo
    "imageSource": "Audi",               // attribution for imageUrl (brand)
    "imageCreditUrl": "https://…",       // official press page the photo came from
    "imageOriginalUrl": "https://…",     // remote original before resizing
    "logoUrl": null,                     // brand logo (only with usage rights!)
    "source": { "name": "Audi", "url": "https://…" },
    "sources": [ /* all sources that reported it; [0] == source */ ],
    "isDemo": false,                     // live data is real-only
    "releaseKind": null,                 // world_premiere|market_premiere|showcar|null
    "market": null,                      // {code,label} for market premieres
    "eventPhase": "deliveries",          // premiere|launch|deliveries|unknown
    "eventName": "Auto Shanghai",        // auto show of the premiere, or null
    "eventCity": "Shanghai",             // (backend/shows.json calendar)
    "confidence": "confirmed",           // confirmed|likely|rumour
    "variantKind": "new_model",          // new_model|derivative|null
    "derivativeType": null,              // police|long_wheelbase|performance|
                                         // special_edition|facelift|
                                         // body_variant|special_vehicle|null
    "createdAt": "2026-12-26",           // date added (drives the app's
                                         // "new in the last 7 days" count)
    "description": {                     // translated server-side, see below
      "en": "…", "de": "…",             // concise summary per UI language
      "original": "…",                   // announcement excerpt (source language)
      "sourceLang": "en", "method": "manual|mymemory|template|…"
    },
    "details": {                         // or null; only stated fields present
      "vehicleType": "SUV",              // canonical EN (Sedan, Wagon, …)
      "drivetrain": "BEV + PHEV",        // code(s): BEV|PHEV|HEV|REEV|ICE|FCEV
      "seats": 7, "powerPs": 530, "powerKw": 390, "rangeKm": 700,
      "price": { "amount": 45000, "currency": "EUR" }, // + optional amountMax, approx
      "highlights": ["Level 3 autonomy", "LiDAR"]  // canonical EN, UI localises
    }
  }]
}
```

### Spec extraction & press images

`details` are extracted rule-based (no LLM) from the title/summary —
**only values the text explicitly states** (vehicle type, drivetrain,
seats, power PS/kW, range, price, highlights like Level 2/3, LiDAR,
800V), with EN/DE + common multilingual terms (incl. 纯电/插混/增程,
马力, 续航, 万元). Nothing is inferred from the model name; ambiguous
numbers (years, screen counts, top speed, fees, tariffs) never become
specs. Existing entries are backfilled from their stored original
announcement; editorial details are never overwritten.

Press images (`imageUrl` + `imageSource` attribution + `imageCreditUrl`
link to the official press page) come **only** from official OEM
sources: media:content / media:thumbnail / image enclosure declared in
an OEM press feed, the YouTube thumbnail of an official channel, or —
when the feed declares no image (typical, e.g. Audi) — the `og:image`
of the linked official press-release page, fetched once server-side at
crawl time and only when the article URL is on the source's official
domain from `sources.json`. News outlets' photos are never hotlinked
and news article pages are never fetched for images — their rights are
theirs or their agencies'. Entries discovered via news can still carry
a photo when an official OEM press/product page for the model exists
(editorial backfill, same attribution rules). The detail view credits
"Photo: <brand>" linking to the press page; without a photo, the
brand-logo stage is shown. Photos remain © their manufacturers, shown
editorially with attribution; takedown requests are honoured promptly
(remove `imageUrl`/`imageSource`/`imageCreditUrl` for the entry).
Motif quality: candidates are scored (large landscape press photos win,
logos/icons/tiny thumbnails lose), so the car is recognisable in the card.
**Resizing/localisation:** the crawler downloads each official press
image once, resizes it to max 1200px wide JPEG q80 (Pillow; optional —
without it the remote URL stays) and stores `assets/photos/<entry-id>.jpg`;
`imageUrl` then points at the local file and `imageOriginalUrl` keeps the
remote original. Existing remote images are localised on the next crawl
enrichment pass. The workflow must install Pillow and commit
`assets/photos` — prepared as `docs/crawl.yml.proposed` for Timo to copy
into `.github/workflows/crawl.yml` (the Muse GitHub App cannot write
workflow files). Until then images stay remote-hotlinked, which works
but can be large (BYD Tai 7 hero: 3840px/411 KB → 1200px/90 KB resized).

### Description translation (EN/DE)

Detail descriptions follow the selected UI language. Translation happens
**once, server-side in the crawler** (`backend/translate.py`) and is stored
in the data file — the frontend never calls a translation API. Provider
chain (all free): MyMemory free API (no key; set the repo variable/secret
`CWR_TRANSLATE_EMAIL` to a contact e-mail to raise the daily quota),
optionally a LibreTranslate instance via `CWR_LIBRETRANSLATE_URL`, and
finally a structured EN/DE template built from the entry's own fields, so
a foreign-language text is never the main description. Only new entries
are translated (input truncated to ~450 chars, hard cap per run); stored
descriptions are the cache. The original announcement excerpt stays
available in the detail sheet under "Original announcement".

### Date normalization

Announcements are vague: *"Sommer 2026"*, *"September 2027"*, *"Q3 2027"*,
*"Ende 2027"*. `backend/date_normalizer.py` converts EN + DE phrases
deterministically (exact dates, months, seasons, quarters, half-years,
early/mid/late, bare years) into `{start, end, precision, label,
originalText}` — **zero AI tokens**. Only snippets the parser cannot resolve
may go to `backend/llm_fallback.py`, which is **disabled by default** and,
if enabled, uses a free option (local [Ollama](https://ollama.com) or a
free-tier hosted API via an OpenAI-compatible endpoint), with on-disk
caching so no snippet is ever sent twice. See that file's docstring for the
`CWR_LLM_*` environment variables.

## Run locally

```bash
cd car-world-radar
python3 -m http.server 8000        # then open http://localhost:8000
python3 -m unittest discover -s backend/tests -v   # backend tests
python3 backend/crawler.py --dry-run               # crawler smoke test
```

No build step, no dependencies: plain HTML/CSS/JS + Python 3 stdlib.

## Deploy on GitHub (Pages + daily crawl)

1. Create the repo and push this folder (repo name/visibility: owner's call).
2. **Settings → Pages → Source: "GitHub Actions"** — `.github/workflows/pages.yml`
   deploys the static site on every push to `main`.
3. `.github/workflows/crawl.yml` runs the tests + crawler **once a day**
   (cron 22:47 UTC, plus manual dispatch; GitHub delays scheduled runs by
   hours — observed 3.6–6.5 h — so data lands in the early morning
   Europe/Berlin) and commits the data files when they changed. A push to
   `main` then redeploys Pages automatically. Note: scheduled workflows
   only run on the default branch, and GitHub may delay/disable schedules
   on inactive forks. The current workflow replacement (persistent crawler
   state, health check, failure issue) is prepared in
   `docs/crawl.yml.proposed` — see "Operations & monitoring".
4. Optional LLM fallback: set repo *variables* `CWR_LLM_ENABLED=1`,
   `CWR_LLM_PROVIDER`, `CWR_LLM_MODEL`, `CWR_LLM_BASE_URL` and the *secret*
   `CWR_LLM_API_KEY` (hosted free tier only). Leave unset to stay 100 %
   rule-based.

## Operations & monitoring (2026-12-28)

- **Run history:** all 8 crawl runs 2026-12-25…28 succeeded (4 scheduled,
  4 manual); no failures. Scheduled runs start hours after their cron
  time (GitHub-side delay), which is why the cron sits at 22:47 UTC.
- **Persistent state:** the crawler's `backend/.cache` (ETag/Last-Modified
  per feed, seen item hashes, feed-health streaks) must survive between
  Actions runs, otherwise every run re-fetches all 166 feeds in full and
  reprocesses old feed items — on 2026-12-28 that resurfaced November
  items as "new" entries. `docs/crawl.yml.proposed` restores/saves the
  cache via `actions/cache` (unique key per run + restore prefix, saved
  only after a successful run). Until Timo copies that file over
  `.github/workflows/crawl.yml` (the Muse GitHub App cannot write
  workflow files), state does not persist and the editorial blocklist
  (`backend/blocklist.json`) is what keeps removed junk out.
- **Health check:** `python3 backend/healthcheck.py` reads the committed
  data only: `generatedAt` age (FAIL > 36 h), entry count, duplicate/demo
  entries, and `data/crawl-status.json` (written by every crawl: last
  run, entry count, per-feed failures/empties with consecutive streaks).
  The proposed workflow runs it plus the data quality gate after the
  crawl and *before* the commit, so junk or a mass feed failure blocks
  publication instead of going live. The crawler always rewrites
  `data/releases.json`, so `generatedAt` is an honest heartbeat even on
  quiet days.
- **Alerting:** the proposed workflow opens (or comments on) a GitHub
  issue on any failure. A scheduled run that never starts cannot alert
  about itself; that case needs an outside check of `generatedAt` /
  crawl-status age (healthcheck against the live data, e.g. a daily
  Muse check) — recommended in addition, not instead.
- **Feed health (checked 2026-12-28 from the research network; Actions
  may differ, streaks in crawl-status are the ground truth):** 108/166
  feeds OK; YouTube RSS answered 503 for 54/62 channels from this
  network (IP rate-limit, not 54 dead channels — do not disable on this
  evidence), Toyota press 403, Le Blog Auto timeout, JLR feeds empty
  upstream (kept enabled). Autoblog Argentina only serves a browser UA
  (415 for the crawler) and was disabled; Foro Coches Eléctricos (ES)
  verified working and enabled instead — still 166 enabled feeds.
  Genesis/Polestar `/rss` URLs return HTML, not feeds, and stay disabled.

## Sources: global radar (verified 2026-12-25, expanded 2026-12-26/27)

`backend/sources.json` holds 407 registered sources; **202 feeds and
16 HTML/JSON press adapters are enabled (218 total)** — every one fetched and verified
(HTTP 200, parses, recent items) before enabling. Feed URLs are never
guessed. Press adapters (2026-12-28, Timo-approved) cover OEM/JV press
pages without RSS: a source carries an `adapter` (list-page URL +
link/date/title patterns, or the public JSON list endpoint the page
itself calls); the crawler reads headlines/links/dates only, once a
day, honours robots.txt (incl. crawl-delay), uses conditional
requests/content hash, and records adapter health like feed health
(0 items or robots-blocked counts towards the chronic-empty warning).
No bot-wall or login bypass: SAIC-VW (signed CMS API), Dongfeng Nissan
(JS app, news column id not discoverable) and Ferrari (403 bot wall)
stay registry-only with a note. Working adapters: FAW-VW, BMW
Brilliance (via the BMW Group APAC Chinese newsroom it links),
Beijing Benz, GAC Toyota, Dongfeng Honda, SAIC-GM, Mercedes-Benz
Media, Porsche Newsroom, plus (coverage-gap audit 2026-12-28)
Mahindra, Perodua, Bentley Media, Rimac Newsroom, Mazda Newsroom,
Togg Media Center and Bugatti Newsroom. Coverage:

| Tier | Enabled | What |
| --- | ---: | --- |
| OEM press portals (`oem`) | 49 | BMW Group, Volkswagen, Audi, Toyota, Honda, Nissan, Hyundai, Rivian, Subaru, Skoda, Rolls-Royce, Smart, Daihatsu, Stellantis brands (Peugeot/Citroën/Opel/Fiat/Alfa/Maserati/DS/Lancia/Jeep/Vauxhall/Abarth + Stellantis NA), GM brands (Chevrolet/Cadillac/GMC + GM), Aston Martin, Morgan, JLR (feeds currently empty upstream) + 16 press adapters (above) |
| Official social (`social`) | 62 | Official OEM **YouTube** channels via YouTube RSS (VW, BMW, Mercedes-Benz, Audi, Porsche, Toyota, Hyundai, Kia, Ford, Tesla, BYD, NIO, XPeng, Geely, Chery, VinFast, Tata, Renault, Volvo, Nissan, Honda, Peugeot, Stellantis, MG, Xiaomi, Rivian, Lucid, Skoda, Dacia, Mahindra, Proton, Togg) |
| News (`news`) | 97 | CarNewsChina, CnEVPost, Electrek, Gasgoo 盖世汽车 (zh new-cars/NEV/OEM), InsideChinaAuto, InsideEVs, CleanTechnica, RushLane/MotorBeam/AutoX (IN), DetikOto (ID), CarGuide.ph (PH), Kuruma News (JP), AutoTribune/AutoDaily/CarTVNews (KR), Autolife Thailand, Engear (MY), WhichCar (AU), Stuff Motoring (NZ), The Citizen Motoring (ZA), AutoPapo (BR) + more across languages/regions |

Enabled-source languages: en 141, zh 11, es 7, ko 6, ja 5, tr/fr/it/pt 4,
de/fa 3, ar/nl/pl/th/vi 2, cs/el/id/ro/ru/sv 1. Keyword filter and
date parser cover EN/DE/ES/FR/IT/PT/NL/PL/TR/JA/KO/ZH/VI/ID/TH/AR/FA plus
CS/EL/RO/RU/SV release terms; brand detection includes native-script
aliases (比亚迪=BYD, トヨタ=Toyota, 현대=Hyundai, هيونداي=Hyundai,
ایران خودرو=Iran Khodro, …). Arabic-script matching folds ي/ك vs ی/ک,
Arabic-Indic/Persian digits and ZWNJ; dates resolve Arabic + Levantine
Gregorian months, Persian Jalali months/years (آذر ۱۴۰۵ = Nov/Dec 2026)
and Hijri months (رجب ١٤٤٨ ≈ Dec 2026/Jan 2027, tabular, month precision). Dates also resolve
relative/bare-year phrasing ("January 8", "2027 launch", "next year",
明年上市) against the item's publication date, and announced-but-undated
future releases (pre-sale/teaser/official images) are kept as
precision `"tba"` entries instead of being dropped. Auto shows are a
date anchor, not a scraped source: `backend/shows.json` holds the 2027
show calendar (23 shows, multilingual aliases incl. 上海车展/北京车展/
重庆车展/广州车展/成都车展, 東京オートサロン, 서울모빌리티쇼), so a
premiere announced only as "debuts at Auto Shanghai" gets the show's
start date and `eventName`/`eventCity` for the detail view. An explicit
day/month date in the text always wins; month-only shows (Chengdu,
Essen) anchor at month precision, and Paris/Geneva/LA have no 2027
dates and never anchor.

### Coverage-gap audit (2026-12-28)

Data-driven check (89 entries, 189 enabled sources before the audit):
entries by brand country were CN 26, US 24, JP 15, DE 14, KR 4, IT/IN 2,
SE/MY 1 — i.e. 52 of 188 registry brands had any entry, and markets
LATAM, Middle East, Africa, Oceania (except AU 2), Russia/CIS and most
of SE Asia had **zero** entries. Enabled sources by region: Europe/Intl
79, East Asia 52, North America 33, SE Asia 7, South Asia 6, LATAM 5,
Turkey 4, Oceania 2, Russia/CIS 1, Middle East/Africa 0. Biggest gaps
vs expected launch volume: (1) India OEMs (Tata/Maruti 0 entries despite
IN being a top-3 market), (2) SE Asia (Perodua/Proton/VinFast), (3)
LATAM/Mexico, Middle East, Africa, NZ (no sources at all), (4) Korea
domestic OEMs (Kia/Genesis/KG), Japan kei/volume (Suzuki/Mitsubishi/
Mazda), (5) luxury/hypercar (Ferrari, Bentley, Lotus, McLaren, Rimac,
Koenigsegg, Bugatti — all 0 entries), (6) Russia/Iran (Lada, IKCO/SAIPA).

Added after fetch+parse verification with the crawler UA (robots.txt
honoured, no bypass): HTML press adapters for Mahindra, Perodua,
Bentley, Rimac, Mazda, Togg, Bugatti; news feeds Autolife Thailand
(th), Engear (MY, en), WhichCar (AU), Stuff Motoring (NZ), The Citizen
Motoring (ZA — first African source), AutoPapo (BR, pt), CarTVNews
(KR, ko). Registry-only additions: SAIPA, Pars Khodro, Innoson (NG),
Kantanka (GH), Wallyscar (TN), Laraki (MA), Mureza (ZW).

Arabic/Persian support (2026-12-28, Timo-approved): ar/fa release
keywords, rejection junk (recalls/fines/sales schemes), brand + model
aliases, Jalali/Hijri date parsing (above). Enabled after fetch+parse
verification: Saudi Auto + Almuraba (ar, Saudi Arabia), Akharin Khodro,
KhodroDaily and Pedal (fa, Iran) — first Middle East sources. Dry-run
over the five new feeds: 104 items, 0 candidates in the holiday window
(reviews/prices/recalls correctly filtered; brand/model extraction
verified on real headlines). Registry-only: Ceer (SA, no RSS),
Kerman/Bahman/Zamyad/Modiran/Haima/Lamari/Fidelity/Dignity (IR brand
detection), ArabGT (JS, no RSS), YallaMotor/DriveArabia/ContactCars EG
(403), Moteur.ma (no RSS), Khodrobank (no RSS), Asbe Bokhar (418).
IKCO/SAIPA press sites unreachable from the research network
(connection closed) — covered via the Iranian news feeds, retest from
Actions. Egypt/Morocco still have no enabled source.

Remaining gaps, ranked: (1) JS-rendered OEM newsrooms with no SSR anchors
(Kia, Mitsubishi, Maruti Suzuki, Proton, Lotus, Genesis) and custom-XML
Suzuki — needs a JSON-endpoint adapter per site or editorial entries;
(2) bot-walled press sites (Ferrari, Lada, Ford, Volvo, McLaren,
Lamborghini redirect) — retest once from GitHub Actions, never bypass;
(3) Tata PV press (post-demerger filings only), VinFast (headline
outside anchor), Koenigsegg/Cision (quote anchors) — editorial + news
coverage; (4) Mexico/LATAM-es and Russia/CIS news (Motor1 MX/BR,
Autocosmos, Drom, AutoNews.ru blocked/disconnected from the research
network — retest from Actions); (5) China volume still under-covered
relative to >100 launches/year — Gasgoo/CnEVPost remain the firehose.

Honest gaps:
- Many OEMs offer **no public RSS** on their press portals (Mercedes-Benz,
  Porsche, Ferrari, Lamborghini, Lucid, Lotus and essentially all Chinese OEMs
  checked: BYD, NIO, XPeng, Geely, GWM, SAIC/MG, Dongfeng, GAC, Changan,
  Chery, Li Auto — plus VinFast, Tata, Proton). Those brands
  are covered via their YouTube channels and the news feeds instead.
- Some press sites block automated clients (403: Ford media, Volvo,
  Leapmotor, Hongqi, Lada; McLaren press only serves browser UAs) or were
  unreachable from the research network (Kia, Renault, Mazda, Lexus EU,
  Cars.com, Edmunds, L'Argus, Auto Plus; Quattroruote/Top Gear/CAR have no
  RSS). Worth one re-probe from the GitHub Actions runner. Note: Stellantis
  media 403s browser UAs but serves the crawler UA (2026-12-27).
- **Social policy:** X, Instagram, Weibo, Xiaohongshu and Douyin have no
  free official feed/API suitable for this; scraping them would violate
  their ToS, so they are deliberately not crawled. Official YouTube RSS is
  the social channel we can do cleanly. Most videos state no release date
  and are filtered out; premieres/debuts with a date get through.
- Chinese coverage: **Gasgoo 盖世汽车** publishes official category RSS
  (新车/新能源/车企, enabled 2026-12-26) — the main Chinese-model firehose.
  Autohome/Dongchedi/Yiche/D1EV/PCauto/Xcar/Cheshi/Ifeng/Sina/NetEase/Sohu/
  Xchuxing have no usable official feed (checked 2026-12-26); 36kr's feed
  exists but is not well-formed XML. WeChat/Bilibili/Weibo/Xiaohongshu have
  no clean official feed route (public RSSHub instances are blocked/
  unreliable and ToS-risky) and are deliberately not scraped.
- **China joint ventures (checked 2026-12-28):** FAW-VW 一汽-大众,
  SAIC-VW 上汽大众， FAW/SAIC Audi, BMW Brilliance 华晨宝马， Beijing Benz
  北京奔驰， GAC/FAW Toyota, GAC/Dongfeng Honda, Dongfeng Nissan,
  SAIC-GM 上汽通用， Changan Ford/Mazda, DPCA 神龙汽车， Beijing Hyundai,
  Yueda Kia 悦达起亚 and the parent groups FAW/SAIC/Dongfeng/Changan/
  GAC/BAIC/Brilliance all run official sites with **no RSS** (probed:
  no autodiscovery, `/rss`+`/feed` 404/HTML; news goes to WeChat/
  Weibo/Bilibili). They are registry-only in `sources.json`. JV models
  are captured via 10 verified **CnEVPost category feeds** (German/
  Japanese/Korean/American Auto + FAW/SAIC/Dongfeng/GAC/BAIC/Changan;
  the CnEVPost main feed window had 0 JV items, category windows reach
  months back) plus Gasgoo (15-20 JV mentions per 100-item category
  feed). JV compound names （一汽-大众， FAW-VW, GAC Toyota, ...) map to
  the foreign brand with market CN; GAC Mitsubishi/FCA JVs are dissolved
  and registry-only for history.
- **HIMA 鸿蒙智行 (checked 2026-12-28):** Huawei's Harmony Intelligent
  Mobility Alliance — AITO 问界 (Seres), Luxeed 智界 (Chery), Stelato
  享界 (BAIC BluePark), Maextro 尊界 (JAC), Shangjie 尚界 (SAIC).
  hima.auto and the brand sites are marketing/model pages with no RSS
  or news list (announcements via Weibo/WeChat, not scraped), so they
  are registry-only; coverage comes from verified CnEVPost category
  feeds (Huawei, Seres, Chery, JAC, plus existing SAIC/BAIC) and
  Gasgoo. The five brands are classified as HIMA sub-brands in
  `assets/brands.json` with their official logos from hima.auto.
- **Press photos for launch/archive entries:** JSON press adapters
  carry an `imageField` (official cover image, e.g. SAIC-GM
  `cover.cnameUrl`, FAW-VW `exts.0.pcUpload`, GAC Toyota `coverUrl`);
  each run also retries official adapter covers / press-page og:image
  for photo-less existing entries (`backfill_press_photos`), so
  December/archive launch entries do not stay logo-only.
- Middle East has no verified auto-specific feed yet (ArabGT/YallaMotor/
  Drive Arabia bot-blocked from the research network; retest from Actions).

To add a source: find its official RSS/Atom feed, check `robots.txt`/ToS,
fetch it to verify it parses with recent items, then add the entry
(`type`: oem/social/news, `language`, `feedUrl`, `enabled: true`) and run
`python3 backend/crawler.py --dry-run` to inspect candidates first.
The crawler fetches each enabled feed once per daily run, conditional GET,
2 s pacing, max 60 items per feed.

## Android & iOS path (Capacitor)

The web app is the single codebase. When ready:

```bash
npm init -y && npm i @capacitor/core @capacitor/cli
npx cap init "Car Radar" com.example.carworldradar --web-dir .
npx cap add android && npx cap add ios
npx cap sync   # after every web change; open in Android Studio / Xcode to build
```

Notes: `data/releases.json` should then be fetched from the deployed
GitHub Pages URL (so data updates don't need an app release), with the
bundled copy as offline fallback. Push notifications for favourite
brands/models plug into the Settings placeholder via Capacitor plugins.

## Legal notes

- **Images & logos are trademarks of their owners.** Brand logos in
  `assets/logos/` are shown nominatively — only to identify the manufacturer
  of each listed release, never as endorsement. Sources: Simple Icons
  (simpleicons.org, CC0 icon set) and Wikimedia Commons logo files (mostly
  public-domain textlogo/emblem files). To add a logo for a new brand: drop
  the SVG/PNG into `assets/logos/`, add an entry to `assets/brands.json`
  (`logo`, brand `accent` colour, plus the classification below). Logos render on a light plate over the
  dark radar stage with `object-fit: contain`, so any aspect ratio fits
  without cropping. Unknown brands fall back to
  initials; a per-entry `logoUrl` in the data overrides the registry, and a
  press/spy `imageUrl` replaces the logo stage entirely. Only add press
  images where the OEM's press terms allow editorial use, keep attribution
  + source links, and honour takedown requests.
- Respect each source's `robots.txt`/ToS; the crawler identifies itself,
  paces requests, uses conditional GETs and stores only short factual
  metadata (brand, model, date, source link) — not article full text.
- Dates/specs can change; every real entry links to its source so users can
  verify. Crawled entries need a quick human review pass before being
  treated as confirmed: model names are extracted heuristically from
  headlines (explicit model patterns preferred, clause cut-offs, no LLM),
  and the relevance filter requires release language in the title (or a
  strong phrase + date in the summary) and drops price/waiting-time-only
  stories — both can still misjudge unusual headlines.

## Brand coverage audit (2026-12-25)

Checked against Wikipedia's "List of car brands" (Active sections only;
defunct brands with end dates ignored). That list has ~430 active entries,
but many are truck/bus makers, tuners, kit-car and other tiny makers, plus a
few stale entries. We cover the passenger-car brands of real significance
(volume makers, EV startups, regional brands and the Chinese sub-brands that
appear in CnEVPost/CarNewsChina headlines):

- `backend/sources.json`: 175 OEM registry entries (was 56), so the crawler's
  headline brand detection recognises e.g. Aion, Lynk & Co, Lexus, Hongqi,
  Voyah, Denza, Tank, Ora, Buick/Cadillac/Chevrolet, Abarth, Alpine, DS,
  Lancia, Maserati, Smart, Bentley, Lotus, Mini, McLaren, Rolls-Royce,
  Koenigsegg, Maruti Suzuki, Aurus, Luxgen. New entries are registry-only
  (`feedUrl: null`, `enabled: false`) — no new feeds were enabled.
- `assets/brands.json`: 145 entries / 136 logo files (was 68 / 59);
  128 of the 175 OEM entries have a real logo. Notable brands still on the
  initials fallback because no usable logo file was found on Simple Icons or
  Wikimedia Commons: Lexus, Dodge, Lotus, Abarth, Pagani, Hongqi,
  Denza, Roewe, Baojun, Neta, Isuzu, Maybach, Ineos.
- The remaining ~255 Wikipedia "active" entries are mostly truck/bus-only,
  tuner, kit-car or micro makers; they are not in the registry yet. Adding
  one is a data-only change (sources.json + optional brands.json/logo):
  the UI filters are derived from the release data, and brand detection
  reads the registry, so no code change is needed per brand.

## Roadmap

- [x] Verify & enable real source feeds (106 enabled: OEM press, OEM YouTube,
      multilingual news — see Sources)
- [ ] Re-probe 403/unreachable press sites from GitHub Actions; more OEM feeds
- [x] Quality gate: blocklist, cross-source dedupe, confidence levels
- [x] Event type + market badges/filter; spec extraction + press images
- [x] Demo data removed (2026-12-26) — 14 real entries, public beta
- [ ] Editorial review queue for crawled candidates
- [ ] Favourites/watchlist + notifications; units; precision/drivetrain filters
- [ ] Capacitor Android/iOS builds; app-store assets
- [ ] More UI languages; per-market launch dates & pricing

## License

TBD by the repo owner.

## Brand classification (2026-12-27)

Every `assets/brands.json` entry carries `brandType`
(`manufacturer` | `official_subbrand` | `performance_subbrand` |
`independent_tuner`), `parentBrand` (for tuners: the base OEM they tune,
not an owner) and a short `note` in EN/DE. The card shows a tiny
"↳ Parent" / "Independent tuner" marker under the brand name; the detail
view spells the classification out. Alpina is **BMW Alpina** since
1 Jan 2026 — official BMW Group luxury sub-brand below Rolls-Royce, no
longer an independent tuner; its logo is a redrawn simplification of the
Feb 2026 linework emblem (no free vector exists). The crawler attributes
explicit tuner/performance-sub-brand headlines (Brabus, TechArt,
Mercedes-AMG, …) to that brand and marks them performance derivatives,
never new OEM models; "AMG Line" trim and bare M model names do not
rebrand a Mercedes/BMW entry.
