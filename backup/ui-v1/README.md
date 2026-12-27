# UI V1 Backup (pre-redesign, 2026-12-27)

Snapshot of the turquoise/cyan UI before the V2 purple redesign.
Current live commit at backup time: f3dc832 (press photos 41/51) plus
subsequent UI commits up to the period-rows badge removal (269651b);
working tree state as of 2026-12-27 afternoon, SW cache v20.

Contents: index.html, app.js, styles.css, sw.js, manifest.webmanifest,
assets/logo.svg (cyan globe logo).

## Restore V1
1. Copy files back over the repo root:
   cp backup/ui-v1/index.html backup/ui-v1/app.js backup/ui-v1/styles.css \
      backup/ui-v1/sw.js backup/ui-v1/manifest.webmanifest .
   cp backup/ui-v1/assets/logo.svg assets/logo.svg
2. Bump the CACHE version in sw.js (e.g. car-world-radar-v21 -> next number)
   so installed PWAs pick up the restored shell.
3. Push; hard-reload once to drop the V2 cache.
