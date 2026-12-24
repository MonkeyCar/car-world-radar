#!/usr/bin/env python3
"""Car World Radar crawler — server-side only, deliberately low-frequency.

Design goals (see README):
- Runs at most once a day (GitHub Actions cron) — never triggered by users.
- Only fetches sources in sources.json that are enabled AND have a verified
  feedUrl (RSS/Atom). Everything else is just a curated registry entry.
- Conditional requests (ETag / If-Modified-Since) + content-hash dedupe:
  unchanged feeds/items cost no parsing, no LLM tokens, nothing.
- Polite: identifiable User-Agent, >=2s between requests, one pass, no retries
  hammering (single attempt per source per run).
- Keyword filter for release/premiere/launch language (EN/DE + a few ZH terms)
  before any date parsing; date parsing is rule-based (date_normalizer.py).
  The optional LLM fallback is off by default and only sees unresolvable
  snippets, with on-disk caching (llm_fallback.py).
- Merges into data/releases.json, preserving manual/demo entries untouched.

Stdlib only. Usage:
    python3 backend/crawler.py [--dry-run] [--sources PATH] [--output PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from date_normalizer import normalize_date  # noqa: E402
import llm_fallback  # noqa: E402

USER_AGENT = "CarWorldRadar/0.1 (+https://github.com/; release-date aggregator; contact via repo issues)"
KEYWORDS = [
    # English
    "premiere", "world premiere", "debut", "launch", "launches", "launching",
    "release date", "unveil", "revealed", "reveal", "coming soon", "on sale",
    "market launch", "production start", "deliveries begin",
    # German
    "weltpremiere", "premiere", "marktstart", "markteinführung", "enthüllt",
    "vorgestellt", "verkaufsstart", "auslieferung", "erscheint",
    # Chinese (common in CN press releases)
    "上市", "发布", "首发", "亮相", "交付",
]
TAG_RE = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    return html.unescape(TAG_RE.sub(" ", text or "")).strip()


def item_hash(title: str, link: str) -> str:
    return hashlib.sha256(f"{title.strip().lower()}|{link.strip()}".encode()).hexdigest()


def parse_feed(xml_bytes: bytes) -> list[dict]:
    """Parse RSS 2.0 or Atom into [{title, link, summary, published}]."""
    root = ET.fromstring(xml_bytes)
    items = []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for node in root.iter("item"):  # RSS
        items.append({
            "title": strip_html(node.findtext("title", "")),
            "link": (node.findtext("link", "") or "").strip(),
            "summary": strip_html(node.findtext("description", "")),
            "published": (node.findtext("pubDate", "") or "").strip(),
        })
    for node in root.findall(".//atom:entry", ns):  # Atom
        link = ""
        for lnk in node.findall("atom:link", ns):
            if lnk.get("rel") in (None, "alternate"):
                link = lnk.get("href", "")
        items.append({
            "title": strip_html(node.findtext("atom:title", "", ns)),
            "link": link.strip(),
            "summary": strip_html(node.findtext("atom:summary", "", ns)
                                  or node.findtext("atom:content", "", ns)),
            "published": (node.findtext("atom:published", "", ns)
                          or node.findtext("atom:updated", "", ns)).strip(),
        })
    return [i for i in items if i["title"] and i["link"]]


def fetch(url: str, cache_entry: dict) -> tuple[bytes | None, dict]:
    """Conditional GET. Returns (body or None if 304, updated cache entry)."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"}
    if cache_entry.get("etag"):
        headers["If-None-Match"] = cache_entry["etag"]
    if cache_entry.get("lastModified"):
        headers["If-Modified-Since"] = cache_entry["lastModified"]
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read()
            return body, {"etag": resp.headers.get("ETag"),
                          "lastModified": resp.headers.get("Last-Modified")}
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, cache_entry
        raise


def looks_like_release(item: dict) -> bool:
    text = f"{item['title']} {item['summary']}".lower()
    return any(kw in text for kw in KEYWORDS)


# Extra title aliases -> canonical brand as shown in the app. Registry brand
# names like "SAIC / MG" are split on " / " automatically in detect_brand().
BRAND_ALIASES = {
    "vw": "Volkswagen", "mercedes": "Mercedes-Benz", "citroen": "Citroën",
    "xpeng": "XPeng", "nio": "NIO", "skoda": "Skoda", "cupra": "Cupra",
    "xiaomi": "Xiaomi Auto", "gwm": "Great Wall",
}


def detect_brand(text: str, sources: list[dict]) -> tuple[str, str] | None:
    """Find a known OEM brand in a news headline/summary.

    News feeds (CnEVPost, Electrek, ...) cover many manufacturers, so the
    entry's brand must come from the article, not the outlet. Returns
    (brand, brandCountry) for the earliest mention (longest alias wins ties),
    or None when no known brand is mentioned.
    """
    best = None  # (position, -len(alias), brand, country)
    for source in sources:
        if source.get("type") != "oem":
            continue
        aliases = [a.strip() for a in source["brand"].split(" / ")]
        aliases += [a for a, canon in BRAND_ALIASES.items()
                    if canon in aliases or canon == source["brand"]]
        for alias in aliases:
            # Trailing digits allowed (MG4-style model names).
            m = re.search(r"(?<![A-Za-z0-9-])" + re.escape(alias) + r"(?![A-Za-z])",
                          text, re.IGNORECASE)
            if not m:
                continue
            if alias.lower() == "seat" and not m.group(0).isupper():
                continue  # "six-seat" etc. is not the Spanish brand
            brand = BRAND_ALIASES.get(alias.lower(), alias)
            cand = (m.start(), -len(alias), brand, source["country"])
            if best is None or cand[:2] < best[:2]:
                best = cand
    return (best[2], best[3]) if best else None


def model_from_title(title: str, brand: str) -> str:
    """Best-effort model name: title minus brand prefix; editors can fix it.
    Crawled entries are marked isDemo=false but still need human review —
    see README 'Data quality'."""
    t = title.strip()
    for sep in (":", " – ", " - ", " | "):
        if sep in t and len(t.split(sep, 1)[1]) > 3:
            t = t.split(sep, 1)[1].strip() if brand.lower() in t.split(sep, 1)[0].lower() else t
            break
    if t.lower().startswith(brand.lower()):
        t = t[len(brand):].strip(" :-–")
    return t[:120] or title[:120]


def crawl(sources: list[dict], state: dict, delay: float = 2.0) -> tuple[list[dict], dict]:
    """Returns (new release entries, updated state)."""
    seen: set[str] = set(state.get("seenHashes", []))
    feed_cache: dict = state.get("feeds", {})
    new_entries = []
    enabled = [s for s in sources if s.get("enabled") and s.get("feedUrl")]
    print(f"{len(enabled)} enabled source(s) with verified feeds "
          f"({len(sources)} registered in total).")
    for i, source in enumerate(enabled):
        if i:
            time.sleep(delay)  # polite pacing between hosts/requests
        url = source["feedUrl"]
        try:
            body, cache_entry = fetch(url, feed_cache.get(url, {}))
        except Exception as e:  # one bad source must not kill the run
            print(f"  ! {source['brand']}: fetch failed ({e}); skipping")
            continue
        feed_cache[url] = cache_entry
        if body is None:
            print(f"  = {source['brand']}: unchanged (304)")
            continue
        try:
            items = parse_feed(body)
        except ET.ParseError as e:
            print(f"  ! {source['brand']}: feed parse failed ({e}); skipping")
            continue
        fresh = 0
        for item in items:
            h = item_hash(item["title"], item["link"])
            if h in seen:
                continue  # dedupe: unchanged/known items cost nothing further
            seen.add(h)
            if not looks_like_release(item):
                continue
            snippet = f"{item['title']}. {item['summary']}"
            release_date = normalize_date(snippet) or llm_fallback.normalize_with_llm(snippet)
            if not release_date:
                continue  # no date stated -> not a release entry (yet)
            if release_date["end"] < datetime.now(timezone.utc).strftime("%Y-%m-%d"):
                continue  # app shows upcoming releases only
            if source.get("type") == "news":
                detected = (detect_brand(item["title"], sources)
                            or detect_brand(item["summary"], sources))
                if not detected:
                    continue  # outlet is not a brand; unknown maker -> skip
                brand, brand_country = detected
            else:
                brand, brand_country = source["brand"], source["country"]
            fresh += 1
            new_entries.append({
                "id": f"crawl-{h[:12]}",
                "brand": brand,
                "brandCountry": brand_country,
                "model": model_from_title(item["title"], brand),
                "releaseDate": release_date,
                "imageUrl": None,  # press-image rights: only add with permission/licence
                "logoUrl": None,
                "source": {"name": source["brand"], "url": item["link"]},
                "isDemo": False,
                "details": None,  # filled in by editors / later enrichment
            })
        print(f"  + {source['brand']}: {len(items)} items, {fresh} new release candidate(s)")
    state = {"seenHashes": sorted(seen), "feeds": feed_cache}
    return new_entries, state


def merge(existing: dict, new_entries: list[dict]) -> dict:
    by_id = {r["id"]: r for r in existing.get("releases", [])}
    for entry in new_entries:  # manual/demo entries are never overwritten
        by_id.setdefault(entry["id"], entry)
    releases = sorted(by_id.values(),
                        key=lambda r: (r["releaseDate"]["start"], r["brand"], r["model"]))
    return {**existing, "schemaVersion": existing.get("schemaVersion", 1),
            "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "releases": releases}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent.parent
    ap.add_argument("--sources", default=str(root / "backend" / "sources.json"))
    ap.add_argument("--output", default=str(root / "data" / "releases.json"))
    ap.add_argument("--state", default=str(root / "backend" / ".cache" / "state.json"))
    ap.add_argument("--dry-run", action="store_true", help="fetch/parse but write nothing")
    args = ap.parse_args()

    sources = json.loads(Path(args.sources).read_text(encoding="utf-8"))["sources"]
    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    new_entries, state = crawl(sources, state)

    output_path = Path(args.output)
    existing = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() \
        else {"schemaVersion": 1, "releases": []}
    merged = merge(existing, new_entries)
    changed = merged["releases"] != existing.get("releases")
    print(f"{len(new_entries)} new entr{'y' if len(new_entries) == 1 else 'ies'}; "
          f"total {len(merged['releases'])}; changed={changed}")
    if args.dry_run:
        print("Dry run: nothing written.")
        return 0
    if changed:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
