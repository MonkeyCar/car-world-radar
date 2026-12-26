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
- Keyword filter for release/premiere/launch language (EN/DE/ES/FR/IT/PT/
  NL/PL/TR/JA/KO/ZH/VI/ID/TH) before any date parsing; date parsing is
  rule-based (date_normalizer.py).
  The optional LLM fallback is off by default and only sees unresolvable
  snippets, with on-disk caching (llm_fallback.py).
- Merges into data/releases.json, preserving manual/demo entries untouched.

Stdlib only. Usage:
    python3 backend/crawler.py [--dry-run] [--sources PATH] [--output PATH]
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from date_normalizer import normalize_date  # noqa: E402
import llm_fallback  # noqa: E402
import translate  # noqa: E402

USER_AGENT = "CarWorldRadar/0.1 (+https://github.com/; release-date aggregator; contact via repo issues)"
KEYWORDS = [
    # English (incl. YouTube premiere-video titles)
    "premiere", "world premiere", "global debut", "debut", "launch",
    "launches", "launching", "release date", "unveil", "unveiling",
    "revealed", "reveal", "the reveal", "first look", "coming soon",
    "on sale", "market launch", "production start", "deliveries begin",
    # German
    "weltpremiere", "marktstart", "markteinführung", "enthüllt",
    "vorgestellt", "verkaufsstart", "auslieferung", "erscheint",
    # Spanish
    "estreno", "presentación", "presentacion", "lanzamiento", "llega",
    "llegará", "a la venta", "saldrá a la venta", "preventa",
    # French
    "première", "présentation", "presentation", "lancement", "dévoile",
    "dévoilé", "devoile", "commercialisation", "mise en vente",
    "début des ventes",
    # Italian
    "anteprima", "presentazione", "lancio", "debutto", "in vendita", "arriva",
    # Portuguese
    "estreia", "apresentação", "apresentacao", "lançamento", "lancamento",
    "chega", "chegará", "à venda", "pré-venda",
    # Dutch
    "onthulling", "onthuld", "lancering", "introductie", "marktintroductie",
    "verkoopstart", "in de verkoop",
    # Polish (stems cover inflections: prezentacja/prezentację/...)
    "premiera", "premierę", "premiery", "debiut", "zadebiutuje",
    "prezentacj", "wprowadzenie", "wprowadzenia", "w sprzedaży",
    # Turkish
    "tanıtım", "tanıtımı", "tanıtıldı", "tanıtılacak", "lansman",
    "satışa sunulacak", "satışa çıkacak", "ön satış",
    # Japanese
    "発表", "発売", "登場", "世界初公開", "初公開", "公開", "デビュー",
    # Korean
    "출시", "공개", "발표", "데뷔", "사전계약", "사전예약",
    # Chinese (common in CN press releases)
    "上市", "发布", "首发", "亮相", "交付", "预售", "全球首发",
    "正式发布", "上市发布",
    # Vietnamese
    "ra mắt", "giới thiệu", "mở bán", "trình làng",
    # Indonesian
    "meluncur", "diluncurkan", "peluncuran", "diperkenalkan", "dirilis",
    "rilis",
    # Thai
    "เปิดตัว", "วางจำหน่าย", "เปิดให้จอง",
]
TAG_RE = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    return html.unescape(TAG_RE.sub(" ", text or "")).strip()


def item_hash(title: str, link: str) -> str:
    return hashlib.sha256(f"{title.strip().lower()}|{link.strip()}".encode()).hexdigest()


_IMAGE_EXT_RE = re.compile(r"\.(?:jpe?g|png|webp|avif)(?:\?|#|$)", re.I)


def _valid_image_url(url: str | None) -> str | None:
    url = (url or "").strip()
    return url if url.startswith(("http://", "https://")) else None


def _feed_image(node) -> str | None:
    """Image candidate declared by the feed item itself (never scraped
    from the article page): media:content / media:thumbnail / image
    enclosure / itunes:image, or the YouTube thumbnail for yt:videoId.
    Whether it may be USED is decided later by source type (press-image
    rights: OEM press + official YouTube only, never news hotlinks)."""
    video_id = None
    for child in node.iter():
        name = child.tag.rsplit("}", 1)[-1]
        if name == "videoId" and (child.text or "").strip():
            video_id = child.text.strip()
        url = _valid_image_url(child.get("url") or child.get("href"))
        if not url:
            continue
        mtype = (child.get("type") or "").lower()
        if name == "thumbnail":
            return url
        if name == "content" and (child.get("medium") == "image"
                                  or mtype.startswith("image/")
                                  or _IMAGE_EXT_RE.search(url)):
            width = child.get("width")
            if width and width.isdigit() and int(width) < 50:
                continue  # tracking pixel, not a press photo
            return url
        if name == "enclosure" and (mtype.startswith("image/")
                                    or _IMAGE_EXT_RE.search(url)):
            return url
        if name == "image" and _IMAGE_EXT_RE.search(url):
            return url
    if video_id:
        return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    return None


_YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?[^#]*\bv=|shorts/|live/|embed/)|"
    r"youtu\.be/)([\w-]{6,})")


def youtube_thumbnail(url: str | None) -> str | None:
    """Official YouTube thumbnail URL derived from a stored watch URL
    (no scraping). None for non-YouTube links."""
    m = _YOUTUBE_ID_RE.search(url or "")
    return f"https://i.ytimg.com/vi/{m.group(1)}/hqdefault.jpg" if m else None


# --- Official press-page og:image -------------------------------------------
# Many OEM press feeds (e.g. Audi) declare no image in the feed item, while
# the linked press release page carries the official press photo as
# og:image. For OEM/social entries without a feed image we fetch that ONE
# official page server-side (once, at crawl time) and take its og:image.
# News article pages are never fetched for images.

class _OgImageParser(HTMLParser):
    """Collect og:image / twitter:image meta contents in document order."""

    def __init__(self):
        super().__init__()
        self.candidates: list[tuple[int, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        key = (a.get("property") or a.get("name") or "").lower()
        content = a.get("content", "").strip()
        if not content:
            return
        rank = {"og:image": 0, "og:image:url": 1,
                "og:image:secure_url": 1, "twitter:image": 2,
                "twitter:image:src": 2}.get(key)
        if rank is not None:
            self.candidates.append((rank, content))


def extract_og_image(html_text: str, base_url: str) -> str | None:
    """First og:image (else twitter:image) of a page, resolved absolute."""
    parser = _OgImageParser()
    try:
        parser.feed(html_text or "")
    except Exception:
        return None
    for _rank, content in sorted(parser.candidates):
        url = _valid_image_url(urllib.parse.urljoin(base_url, content))
        if url:
            return url
    return None


def _registrable_domain(host: str) -> str:
    """Approximate eTLD+1 (audi.com from www.audi.com / uploads.audi.com)."""
    parts = (host or "").lower().strip(".").split(".")
    if len(parts) <= 2:
        return ".".join(parts)
    # Common second-level suffixes: co.uk, com.au, co.jp, com.cn, ...
    if parts[-2] in ("co", "com", "org", "net", "ac", "gov") \
            and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _official_domains(source: dict) -> set[str]:
    domains = set()
    for key in ("homepageUrl", "feedUrl"):
        host = urllib.parse.urlparse(source.get(key) or "").hostname
        if host:
            domains.add(_registrable_domain(host))
    return domains


def is_official_url(source: dict, url: str | None) -> bool:
    """True if url is on the source's own official domain(s) from
    sources.json (homepage/feed domain, subdomains included)."""
    host = urllib.parse.urlparse(url or "").hostname
    return bool(host) and _registrable_domain(host) in _official_domains(source)


def fetch_og_image(source: dict, item: dict, timeout: float = 15.0) -> str | None:
    """Fetch an OEM/social entry's official press page once and return its
    og:image. Only for oem/social sources and only when the article URL is
    on the source's official domain; anything else returns None without a
    request. Failures are silent (logo stage remains the fallback)."""
    if source.get("type") not in ("oem", "social"):
        return None
    url = item.get("link") or ""
    if not is_official_url(source, url):
        return None
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if "html" not in (resp.headers.get("Content-Type") or "html"):
                return None
            body = resp.read(512_000)  # head/meta only; cap the download
            final_url = resp.geturl()
    except Exception:
        return None
    if not is_official_url(source, final_url):
        return None  # redirected off the official domain: do not trust it
    return extract_og_image(body.decode("utf-8", "replace"), final_url)


def press_image(source: dict, item: dict) -> str | None:
    """Image we may show for a feed item, by source type (rights):
    OEM press feeds and official YouTube channels publish press/video
    imagery for reuse with attribution; news outlets' photos are NOT
    hotlinked (their rights are theirs/their agencies')."""
    stype = source.get("type")
    if stype == "oem":
        return _valid_image_url(item.get("image"))
    if stype == "social":  # official channels; YouTube only for now
        thumb = youtube_thumbnail(item.get("link"))
        if thumb:
            return _valid_image_url(item.get("image")) or thumb
    return None


def parse_feed(xml_bytes: bytes) -> list[dict]:
    """Parse RSS 2.0 or Atom into [{title, link, summary, published, image}]."""
    root = ET.fromstring(xml_bytes)
    items = []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    def local(node, name):
        for child in node:
            if child.tag.rsplit("}", 1)[-1] == name:
                return child.text or ""
        return ""
    # RSS 2.0 (<item>) and RSS 1.0/RDF (namespaced <item>, e.g. Car Watch JP)
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "item":
            continue
        items.append({
            "title": strip_html(local(node, "title")),
            "link": local(node, "link").strip(),
            "summary": strip_html(local(node, "description")),
            "published": local(node, "pubDate").strip() or local(node, "date").strip(),
            "image": _feed_image(node),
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
            "image": _feed_image(node),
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


# Strong release language: enough on its own in a title, or in the summary
# when a date is stated there too. Generic announcement words (JA 発表/公開,
# KO 발표/공개, ID rilis, bare ES llega / PT chega) are deliberately only in
# KEYWORDS above, so a passing mention in body text is not enough.
STRONG_KEYWORDS = [
    "launch", "debut", "unveil", "unveiling", "premiere", "reveal",
    "the reveal", "first look", "on sale", "goes on sale", "go on sale",
    "market launch", "deliveries begin", "coming to", "arrives in",
    "arriving in", "production start",
    "weltpremiere", "marktstart", "markteinführung", "enthüllt",
    "vorgestellt", "verkaufsstart", "auslieferung beginnt",
    # ES / FR / IT / PT
    "estreno", "presentación", "presentacion", "lanzamiento", "a la venta",
    "llega en", "llega a", "llegará",
    "première", "présentation", "presentation", "lancement", "dévoile",
    "dévoilé", "devoile", "commercialisation", "mise en vente",
    "anteprima", "presentazione", "lancio", "debutto", "in vendita",
    "estreia", "apresentação", "apresentacao", "lançamento", "lancamento",
    "à venda", "chega em", "chegará",
    # NL / PL / TR
    "onthulling", "onthuld", "lancering", "introductie", "verkoopstart",
    "premiera", "premierę", "debiut", "zadebiutuje", "prezentacj",
    "wprowadzenie", "wprowadzenia", "w sprzedaży",
    "tanıtım", "tanıtıldı", "tanıtılacak", "lansman",
    "satışa sunulacak", "satışa çıkacak",
    # JA / KO / ZH
    "発売", "登場", "世界初公開", "初公開", "デビュー",
    "출시", "데뷔", "사전계약", "사전예약",
    "上市", "首发", "亮相", "交付", "预售", "全球首发", "正式发布",
    # VI / ID / TH
    "ra mắt", "giới thiệu", "mở bán", "trình làng",
    "meluncur", "diluncurkan", "peluncuran", "diperkenalkan",
    "เปิดตัว", "วางจำหน่าย",
]
# Title words that make a story price/waiting-time news rather than a release.
PRICE_MARKERS = ["now costs", "costs $", "costs €", "price", "prices",
                 "pricing", "wait until", "waiting time", "$", "€",
                 "precio", "precios", "prix", "prezzo", "prezzi",
                 "preço", "preços", "preco", "prijs", "prijzen",
                 "cena", "ceny", "cenę", "cenie", "fiyat", "fiyatı", "fiyatlar",
                 "価格", "가격", "价格", "售价", "giá", "harga", "ราคา"]


def _contains_any(text: str, terms: list[str]) -> bool:
    """Any term in text? Latin-script terms must start at a word boundary
    (prefix match, so "launch" still hits "launches"), which keeps IT
    "bilancio" (balance sheet) from matching "lancio" and ES "escena"
    from matching PL "cena". CJK/Thai/Hangul terms match as substrings,
    since those scripts do not delimit words with spaces."""
    for term in terms:
        if term[0].isascii() or ord(term[0]) < 0x250:  # Latin script
            if re.search(r"(?<!\w)" + re.escape(term), text):
                return True
        elif term in text:
            return True
    return False


def _contains_price_marker(text: str) -> bool:
    """Price markers as whole words, so "priceless" is not price news and
    ES "escena" does not trip PL "cena". Symbols/CJK match as substrings."""
    for term in PRICE_MARKERS:
        if term[0].isalpha() and ord(term[0]) < 0x250:
            if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text):
                return True
        elif term in text:
            return True
    return False


# --- Relevance rejection (quality gate, from the 2026-12-26 junk) ----------
# Strong signals only, mostly TITLE-only: a summary may legitimately mention
# a race car / used-car market next to a real road-model launch (e.g. the
# Tank 700 GF story also covers a GT3 racer). Each rule returns a short
# reason string so tests and logs can name why an item was dropped.
_MOTORSPORT_TITLE_TERMS = [
    "formula 1", "formula-1", "formula one", "formel 1", "formel-1",
    "formula e", "formel e",
    "rally", "rallye", "race car", "racecar", "racing car", "rennwagen",
    "voiture de course", "coche de carreras", "auto da corsa",
    "carro de corrida", "raceauto", "samochód wyścigowy",
    "yarış otomobili", "レーシングカー", "경주차", "赛车",
]
# Short codes must match as whole words, so a Ford "F150" is not "F1".
_MOTORSPORT_TITLE_CODES = ["f1", "f-1", "wrc", "rally1", "motogp",
                           "nascar", "indycar"]
_AUCTION_TITLE_TERMS = [
    "auction", "versteigerung", "versteigert", "auktion", "subasta",
    "enchères", "encheres", "asta", "leilão", "leilao", "veiling",
    "aukcja", "aukcji", "açık artırma", "オークション", "경매", "拍卖",
    "đấu giá", "lelang", "ประมูล",
]
_MOTORCYCLE_TITLE_TERMS = [
    "motorcycle", "motorbike", "scooter", "motorrad", "motorroller",
    "kleinkraftrad", "motocicleta", "motocyclette", "motocicletta",
    "motorfiets", "motocykl", "motosiklet", "オートバイ", "오토바이",
    "스쿠터", "摩托车", "踏板车", "xe máy", "sepeda motor",
    "รถจักรยานยนต์", "สกู๊ตเตอร์",
]
# German "Roller" (scooter) as a whole word only, never "rollercoaster".
_MOTORCYCLE_TITLE_CODES = ["roller", "rollers"]
_USED_CAR_TITLE_TERMS = [
    "used car", "used-car", "gebrauchtwagen", "중고차", "中古車", "二手车",
    "coche usado", "coches usados", "voiture d'occasion", "auto usata",
    "carro usado", "tweedehands auto", "samochód używany", "ikinci el",
    "xe cũ", "mobil bekas", "รถมือสอง",
]
# Tech/developer conferences are events, not vehicles (Hyundai Pleos 27).
_CONFERENCE_STRONG_TERMS = [
    "developer conference", "tech conference", "technology conference",
    "software conference", "ai conference", "keynote",
    "entwicklerkonferenz", "technologiekonferenz", "softwarekonferenz",
    "开发者大会", "技术大会", "개발자 컨퍼런스", "테크 컨퍼런스",
]
_CONFERENCE_GENERIC_TERMS = [
    "conference", "konferenz", "conférence", "conferencia", "conferenza",
    "conferência", "conferentie", "konferencja", "konferans",
    "カンファレンス", "컨퍼런스",
]
_VEHICLE_WORDS = [
    "suv", "sedan", "hatchback", "coupe", "coupé", "pickup", "van", "mpv",
    "electric car", "elektroauto", "fahrzeug", "vehicle", "汽车", "电动车",
    "차량", "자동차", "新型車",
]
# A road model going on sale escapes the motorsport/conference rules:
# "GR Yaris on sale, WRC-inspired" is a release, "Rally1 unveil" is not.
_ROAD_SALE_TERMS = [
    "on sale", "goes on sale", "market launch", "verkaufsstart",
    "marktstart", "markteinführung", "in den verkauf", "orders open",
    "order books", "pre-order", "preorder", "vorbestell", "a la venta",
    "mise en vente", "in vendita", "à venda", "in de verkoop",
    "w sprzedaży", "satışa sunulacak", "発売", "출시", "上市", "预售",
    "mở bán",
]


def _contains_code(text: str, codes: list[str]) -> bool:
    """Whole-word match for short codes ("f1" must not hit "F150")."""
    return any(re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", text)
               for c in codes)


def rejection_reason(item: dict) -> str | None:
    """Why this item is definitely not a car release, or None.

    Conservative by design: only the junk patterns actually seen on
    2026-12-26 (motorsport, auctions, motorcycles/scooters, tech
    conferences without a vehicle, used-car prices), each on a strong
    title signal. The brand-in-passing rule needs the source list, so it
    lives in crawl() via detect_brand_prominent()."""
    title = item["title"].lower()
    summary = item.get("summary", "").lower()
    road_sale = _contains_any(f"{title}. {summary}", _ROAD_SALE_TERMS)
    if not road_sale and (_contains_any(title, _MOTORSPORT_TITLE_TERMS)
                          or _contains_code(title, _MOTORSPORT_TITLE_CODES)):
        return "motorsport"
    if _contains_any(title, _AUCTION_TITLE_TERMS):
        return "auction"
    if _contains_any(title, _MOTORCYCLE_TITLE_TERMS) \
            or _contains_code(title, _MOTORCYCLE_TITLE_CODES):
        return "motorcycle"
    if _contains_any(title, _USED_CAR_TITLE_TERMS):
        return "used-car"
    # Conference: strong phrases may sit in the summary lead; a generic
    # "conference" only counts in the title with no model named there.
    # A vehicle actually being unveiled/sold at a conference still passes.
    vehicle_signal = _contains_any(title, _VEHICLE_WORDS) and (
        road_sale or _contains_any(title, STRONG_KEYWORDS))
    # "... SU7 world premiere at tech conference": a named model being
    # premiered/unveiled/sold there is a release, not a conference item.
    if not vehicle_signal and _model_candidates(item["title"]) \
            and _contains_any(title, ["world premiere", "premiere", "unveil",
                                      "on sale", "market launch",
                                      "weltpremiere", "enthüllt"]):
        vehicle_signal = True
    if not vehicle_signal:
        if _contains_any(f"{title}. {summary[:300]}",
                         _CONFERENCE_STRONG_TERMS):
            return "conference"
        if _contains_any(title, _CONFERENCE_GENERIC_TERMS) \
                and not _model_candidates(item["title"]):
            return "conference"
    return None


def looks_like_release(item: dict) -> bool:
    """Release-ish? Tightened after the first real crawl (2026-12-25):

    - A release keyword in the TITLE counts.
    - Otherwise the summary needs a strong phrase AND a stated date
      (a passing mention of "launch" in body text is not enough).
    - Price/waiting-time-dominated titles are rejected unless the title
      itself also announces a launch/debut/unveil/on-sale.
    - Known junk patterns (motorsport, auction, motorcycle, used-car,
      tech conference) are rejected outright: rejection_reason().
    """
    if rejection_reason(item):
        return False
    title = item["title"].lower()
    summary = item.get("summary", "").lower()
    # Corporate/lifestyle press noise (appointments, golf, Christmas, art):
    # OEM press feeds mix these in; they are never vehicle releases.
    if any(w in title for w in (
            "appointment", "appoints", "leadership", "regional director",
            "christmas", "golf", "handmade", "paper cutting", "art exhibition",
            "sponsorship", "partnership with", "financial results",
            "sales figures", "deliveries in", "record sales")):
        return False
    title_strong = _contains_any(title, STRONG_KEYWORDS)
    if _contains_price_marker(title) and not title_strong:
        return False
    if title_strong or _contains_any(title, KEYWORDS):
        return True
    if _contains_any(summary, STRONG_KEYWORDS) \
            and normalize_date(item.get("summary", "")):
        return True
    return False


# Extra title aliases -> canonical brand as shown in the app. Registry brand
# names like "SAIC / MG" are split on " / " automatically in detect_brand().
BRAND_ALIASES = {
    "vw": "Volkswagen", "mercedes": "Mercedes-Benz", "citroen": "Citroën",
    "xpeng": "XPeng", "nio": "NIO", "skoda": "Skoda", "cupra": "Cupra",
    "xiaomi": "Xiaomi Auto", "gwm": "Great Wall",
    "great wall motors": "Great Wall", "saic motor": "SAIC", "mg motor": "MG",
    "lynk&co": "Lynk & Co", "lynk and co": "Lynk & Co",
    "chang'an": "Changan", "gac aion": "Aion",
}
# Brand names that are also ordinary words: only count them when written
# like a brand (not lowercase) and followed by a model-ish token, so
# "smart SUV" / "mini hatchback" / "tank capacity" are not brand mentions.
_GENERIC_BRAND_WORDS = {"smart", "mini", "tank", "ora", "alpine", "karma",
                        "lotus", "ram", "ds", "century", "morgan", "freelander"}


def detect_brand(text: str, sources: list[dict]) -> tuple[str, str] | None:
    """Find a known OEM brand in a news headline/summary.

    News feeds (CnEVPost, Electrek, ...) cover many manufacturers, so the
    entry's brand must come from the article, not the outlet. Returns
    (brand, brandCountry) for the earliest mention (longest alias wins ties),
    or None when no known brand is mentioned.
    """
    best = None  # (position, -len(alias), brand, country)
    for source in sources:
        # OEM press feeds and official social channels (e.g. YouTube) both
        # register their brand; news outlets never do.
        if source.get("type") not in ("oem", "social"):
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
            if alias.lower() in _GENERIC_BRAND_WORDS:
                rest = text[m.end():].lstrip()
                if not rest or not (rest[0].isupper() or rest[0].isdigit() or rest[0] == "#"):
                    continue
                if m.group(0).islower() and not (rest[0].isdigit() or rest[0] == "#"):
                    continue
            brand = BRAND_ALIASES.get(alias.lower(), alias)
            cand = (m.start(), -len(alias), brand, source["country"])
            if best is None or cand[:2] < best[:2]:
                best = cand
    return (best[2], best[3]) if best else None


def detect_brand_prominent(title: str, summary: str,
                           sources: list[dict]) -> tuple[str, str] | None:
    """Brand for a news item, only when mentioned prominently.

    The brand must appear in the title or the first ~200 characters of
    the summary. A brand mentioned only deeper in the text is mentioned
    in passing (the Alpine F1 story was misattributed to Ferrari, the
    Kode28 to its designer's former employer) and must not claim the
    entry; such items are skipped rather than misattributed."""
    return (detect_brand(title, sources)
            or detect_brand((summary or "")[:200], sources))


# --- Model-name extraction -------------------------------------------------
# Headlines are sentences ("BYD presses ahead with ... launch for Ti 7
# despite ..."), but the app needs just the model ("Ti 7"). Heuristics only,
# no LLM: prefer explicit model patterns, cut at clause boundaries, and fall
# back to a shortened headline. Editors can still fix entries by hand.

# Words that are never part of a model name (headline verbs, descriptors).
_NON_MODEL_WORDS = {
    "the", "a", "an", "new", "first", "next", "all-new", "all", "electric",
    "stretched", "six-seat", "seven-seat", "five-seat", "joint", "brand",
    "suv", "suvs", "sedan", "hatchback", "coupe", "convertible", "wagon",
    "pickup", "truck", "van", "racer", "police", "concept", "production",
    "version", "edition", "series", "model", "models", "flagship",
}
# Clause starters: everything from here on is headline, not model name.
_CLAUSE_CUT = re.compile(
    r"\s+(?:ahead of|despite|as|with|without|for|in|on|at|to|from|after|"
    r"before|during|by|becomes|become|is|are|was|will|now|targets?|"
    r"plans?|says?|said|unveils?|reveals?|launches?|debuts?|ships?|"
    r"costs?|gets?|goes|coming|arrives?|reportedly|allegedly|"
    r"feiert|kommt|startet|"
    r"enthüllt|stellt|präsentiert)\b.*$", re.IGNORECASE)

_MODEL_PATTERNS = [
    # Tesla-style: "Model Y L", "Model 3"
    (re.compile(r"\bModel\s+[A-Z0-9](?:\s+[A-Z])?\b"), 100),
    # VW-style: "ID. Buzz", "ID.4", "ID. Golf"
    (re.compile(r"\bID\.\s?[A-Z][a-z]+|\bID\.\d\b"), 95),
    # Named + number (+ suffix): "Tank 700 GF", "Freelander 8", "Ti 7",
    # "Seal 08", "Golf 8" — number must not be a year.
    (re.compile(r"\b[A-Z][a-zA-Z]{1,14}\s+(?!(?:19|20)\d\d\b)\d{1,4}"
                r"(?:\s+[A-Z]{1,3})?\b"), 90),
    # Alphanumeric codes: "R2", "MG4", "ET9", "7GT", "9X"
    (re.compile(r"\b[A-Z]{1,3}\d{1,3}[A-Za-z]{0,2}\b|\b\d[A-Z]{1,3}\b"), 80),
    # Mixed-case codes without space: "Ti7", "Seal08", "Ioniq9"
    (re.compile(r"\b[A-Z][a-z]{1,10}\d{1,4}[A-Za-z]{0,2}\b"), 85),
]
_MONTH_WORDS = {"january", "february", "march", "april", "may", "june",
                "july", "august", "september", "october", "november",
                "december", "januar", "februar", "märz", "mai", "juni",
                "juli", "oktober", "dezember"}


def _model_candidates(text: str) -> list[tuple[int, int, str]]:
    """(score, position, candidate) for explicit model patterns in text."""
    out = []
    for pattern, score in _MODEL_PATTERNS:
        for m in pattern.finditer(text):
            cand = m.group(0).strip()
            first = cand.split()[0].lower().strip(".")
            if first in _NON_MODEL_WORDS:
                continue
            if any(first.startswith(m) and first[len(m):].isdigit()
                   for m in _MONTH_WORDS):
                continue  # "September2027" is a date, not a model
            if re.fullmatch(r"(?:19|20)\d\d", cand):
                continue  # a year, not a model
            if re.fullmatch(r"V\d{1,2}|\dL|\d\.\dL", cand) \
                    or (m.start() > 0 and text[m.start() - 1] == "."):
                continue  # engine spec ("3.0L V6"), not a model
            # Reward longer, more specific names ("Tank 700 GF" > "GT3").
            out.append((score + min(len(cand), 15), m.start(), cand))
    return out


def _multi_model(text: str, context: str = "") -> str | None:
    """Several short model codes named together -> '7GT / 9X / 8X'.

    Codes come from `text`; the "models" context may be in the title while
    the codes themselves are only named in the summary."""
    codes = []
    for m in re.finditer(r"\b\d[A-Z]{1,3}\b|\b[A-Z]{1,3}\d{1,3}[A-Za-z]{0,2}\b", text):
        code = m.group(0)
        if code not in codes and not re.fullmatch(r"(?:19|20)\d\d|V\d{1,2}|\dL", code):
            codes.append(code)
    if len(codes) >= 2 and re.search(r"\bmodels?\b|\bmodelle\b",
                                     context or text, re.I):
        return " / ".join(codes[:4])
    return None


def model_from_title(title: str, brand: str, summary: str = "") -> str:
    """Extract a clean model name from a headline (see notes above)."""
    t = re.sub(r"\s+", " ", title).strip()
    # Drop a "Brand: ..." / "Brand – ..." prefix segment.
    for sep in (":", " – ", " - ", " | "):
        if sep in t:
            head, rest = t.split(sep, 1)
            if brand.lower() in head.lower() and len(rest.strip()) > 3 \
                    and not _model_candidates(head):
                t = rest.strip()
            break

    # Multi-model announcements ("3 new models: 7GT, 9X, 8X").
    multi = _multi_model(t) or _multi_model(summary, context=t)
    if multi and not _model_candidates(t):
        return multi[:40]

    # Best explicit model pattern in the title; ties -> earliest mention.
    candidates = _model_candidates(t)
    if candidates:
        # A candidate right after "launch for / unveils / reveals" etc. is
        # almost certainly the announced car, even if another code appears.
        for m in re.finditer(r"(?:launch for|unveils?|reveals?|debut of|"
                             r"premiere of|enthüllt|stellt)\s+(?:the\s+|den\s+|die\s+|das\s+)?",
                             t, re.IGNORECASE):
            after = [c for c in candidates if m.end() - 1 <= c[1] <= m.end() + 60]
            if after:  # best-scoring nearby candidate (descriptors may precede it)
                return max(after, key=lambda c: (c[0], -c[1]))[2][:40]
        return max(candidates, key=lambda c: (c[0], -c[1]))[2][:40]

    # Fallback: strip brand/alias + leading verbs, cut the clause, cap it.
    aliases = [brand] + [a for a, canon in BRAND_ALIASES.items() if canon == brand]
    s = t
    for alias in sorted(aliases, key=len, reverse=True):
        s = re.sub(r"^" + re.escape(alias) + r"\b[\s:–-]*", "", s, flags=re.I)
    s = re.sub(r"^(?:unveils?|reveals?|launches?|says?|ships? first|"
               r"presses ahead with|enthüllt|stellt vor|präsentiert)\s+",
               "", s, flags=re.IGNORECASE)
    s = _CLAUSE_CUT.sub("", s).strip(" ,:–-")
    s = re.sub(r"^(?:the|a|an|der|die|das|den)\s+", "", s, flags=re.I)
    if len(s) > 40:  # shorten at a word boundary
        s = s[:40].rsplit(" ", 1)[0].strip(" ,:–-")
    return s or t[:40]


# --- Release-kind classification (world premiere / market premiere / showcar)
# Rule-based, multilingual, conservative: no clear signal -> (None, None),
# the UI then simply shows no kind badge. Market = {code, label} with an
# ISO country code, or a region code (EU/AS/NA/SA/AF/OC/ME) when only a
# continent/region is announced ("Europa-Start" -> EU).
_SHOWCAR_TERMS = [
    "concept car", "show car", "showcar", "concept model", "concept vehicle",
    "design study", "designstudie", "studie", "konzeptfahrzeug", "konzeptauto",
    "コンセプトモデル", "コンセプトカー", "概念车", "콘셉트카", "콘셉트 모델",
    "voiture concept", "coche concepto", "auto concetto", "carro conceito",
    "conceptauto", "samochód koncepcyjny", "konsept otomobil", "xe ý tưởng",
    "mobil konsep", "รถต้นแบบ",
]
_WORLD_PREMIERE_TERMS = [
    "world premiere", "world-premiere", "global debut", "global premiere",
    "world debut", "weltpremiere", "weltdebüt", "première mondiale",
    "estreno mundial", "anteprima mondiale", "estreia mundial",
    "wereldpremière", "światowa premiera", "dünya prömiyeri",
    "世界首发", "全球首发", "全球首秀", "世界初公開", "세계 최초 공개",
    "월드 프리미어", "ra mắt toàn cầu", "debut global", "เปิดตัวระดับโลก",
]
# (aliases, code, label) — aliases matched case-insensitively.
_MARKETS = [
    (["south korea", "korea", "한국", "대한민국"], "KR", "South Korea"),
    (["australia", "australien"], "AU", "Australia"),
    (["malaysia"], "MY", "Malaysia"),
    (["canada", "kanada", "canadian"], "CA", "Canada"),
    (["middle east", "naher osten", "nahen osten"], "ME", "Middle East"),
    (["europe", "europa", "european", "europeo", "europea", "europäisch",
      "europäische", "europäischen", "europäischer"], "EU", "Europe"),
    (["north america", "nordamerika"], "NA", "North America"),
    (["south america", "südamerika", "lateinamerika", "latin america"], "SA", "South America"),
    (["asia", "asien", "asian"], "AS", "Asia"),
    (["africa", "afrika"], "AF", "Africa"),
    (["oceania", "ozeanien"], "OC", "Oceania"),
    (["germany", "deutschland"], "DE", "Germany"),
    (["china", "中国"], "CN", "China"),
    (["japan", "日本"], "JP", "Japan"),
    (["united states", "usa", "u.s.", "amerika"], "US", "United States"),
    (["united kingdom", "britain", "großbritannien", "england"], "GB", "United Kingdom"),
    (["france", "frankreich"], "FR", "France"),
    (["spain", "spanien", "españa"], "ES", "Spain"),
    (["italy", "italien", "italia"], "IT", "Italy"),
    (["india", "indien"], "IN", "India"),
    (["brazil", "brasilien", "brasil"], "BR", "Brazil"),
    (["thailand"], "TH", "Thailand"),
    (["vietnam"], "VN", "Vietnam"),
    (["indonesia", "indonesien"], "ID", "Indonesia"),
    (["turkey", "türkiye", "türkei"], "TR", "Turkey"),
    (["netherlands", "niederlande", "nederland"], "NL", "Netherlands"),
    (["poland", "polen", "polska"], "PL", "Poland"),
    (["sweden", "schweden"], "SE", "Sweden"),
    (["czechia", "tschechien", "česko"], "CZ", "Czechia"),
    (["romania", "rumänien"], "RO", "Romania"),
    (["russia", "russland"], "RU", "Russia"),
    (["mexico", "mexiko", "méxico"], "MX", "Mexico"),
    (["argentina", "argentinien"], "AR", "Argentina"),
    (["colombia", "kolumbien"], "CO", "Colombia"),
    (["philippines"], "PH", "Philippines"),
    (["taiwan"], "TW", "Taiwan"),
    (["singapore", "singapur"], "SG", "Singapore"),
    (["new zealand", "neuseeland"], "NZ", "New Zealand"),
    (["south africa", "südafrika"], "ZA", "South Africa"),
    (["saudi arabia"], "SA", "Saudi Arabia"),
    (["united arab emirates", "uae", "dubai"], "AE", "United Arab Emirates"),
    (["austria", "österreich"], "AT", "Austria"),
    (["switzerland", "schweiz"], "CH", "Switzerland"),
    (["belgium", "belgien"], "BE", "Belgium"),
    (["norway", "norwegen"], "NO", "Norway"),
    (["denmark", "dänemark"], "DK", "Denmark"),
    (["finland", "finnland"], "FI", "Finland"),
    (["portugal"], "PT", "Portugal"),
    (["greece", "griechenland"], "GR", "Greece"),
    (["hungary", "ungarn"], "HU", "Hungary"),
    (["ukraine"], "UA", "Ukraine"),
]
# Country name (as in sources.json) -> market, for "domestic launch" (국내 출시).
_COUNTRY_MARKET = {label: (code, label) for _a, code, label in _MARKETS}
_LAUNCH_NEAR = [
    "launch", "debut", "premiere", "estreno", "lanzamiento", "lancement",
    "lancio", "lançamento", "lancamento", "lancering", "premiera", "lansman",
    "marktstart", "markteinführung", "europa-start", "start in", "coming to",
    "arrives in", "arriving in", "on sale", "market", "ships to", "출시",
    "上市", "発売", "初公開", "ra mắt", "meluncur", "diluncurkan",
    "peluncuran", "เปิดตัว", "tanıtım", "introductie", "wprowadzenie",
    "llega a", "chega a", "introduction in",
]


def classify_release(title: str, summary: str = "",
                     source_country: str | None = None) -> tuple[str | None, dict | None]:
    """(releaseKind, market) for a feed item; (None, None) when unclear.

    Priority: explicit showcar/concept > world premiere > market premiere.
    A market needs a launch-ish word near the market name, so a passing
    country mention ("lawsuit in Australia blocks the launch" far away,
    brand home country in a dateline) does not invent a market premiere.
    """
    text = f"{title}. {summary}"
    low = text.lower()
    if _contains_any(low, _SHOWCAR_TERMS):
        return "showcar", None
    if _contains_any(low, _WORLD_PREMIERE_TERMS):
        return "world_premiere", None
    # "Domestic launch" in a Korean outlet = South Korea market, etc.
    if "국내" in text and "출시" in text and source_country in _COUNTRY_MARKET:
        code, label = _COUNTRY_MARKET[source_country]
        return "market_premiere", {"code": code, "label": label}
    best = None  # (distance launch<->market, code, label)
    for aliases, code, label in _MARKETS:
        for alias in aliases:
            for m in re.finditer(re.escape(alias), low):
                if alias[0].isascii() and (
                        (m.start() > 0 and (low[m.start() - 1].isalnum()))
                        or (m.end() < len(low) and low[m.end()].isalpha())):
                    continue  # part of a longer word, not the market name
                window = low[max(0, m.start() - 70):m.end() + 70]
                hits = [abs(window.find(t) - 70) for t in _LAUNCH_NEAR if t in window]
                if hits and (best is None or min(hits) < best[0]):
                    best = (min(hits), code, label)
    if best:
        return "market_premiere", {"code": best[1], "label": best[2]}
    return None, None


# --- Event phase (premiere / launch / deliveries / unknown) -----------------
# releaseKind says WHAT KIND of premiere it is (world/market/showcar);
# eventPhase says WHICH MILESTONE the date refers to. A date can also be a
# market launch / on-sale date or the start of customer deliveries, which
# releaseKind alone cannot express (Audi Nuvolari: deliveries H1 2027).
# Priority: an explicit releaseKind is a premiere by definition (showcars
# debut at a show), so it wins over the text. Otherwise the latest
# milestone mentioned wins (deliveries > launch > premiere): stories
# routinely recap the unveiling before naming the launch/delivery date
# the entry actually carries. Launch/delivery signals are phrases, not
# bare words, so a "Launch Series" trim or quarterly "deliveries rose"
# sales figures do not invent a phase. No clear signal -> "unknown".
_DELIVERIES_TERMS = [
    # EN: "deliveries ... will begin" may have words in between, handled
    # by the regex below; these are the fixed phrases.
    "first deliveries", "customer deliveries", "start of deliveries",
    "begin deliveries", "beginning deliveries", "starts delivering",
    "start delivering", "begin delivering", "delivery begins",
    "delivery starts", "deliveries scheduled", "deliveries planned",
    "deliveries expected", "customer handovers", "handovers begin",
    "handed over to customers", "first customer cars",
    # DE
    "auslieferung beginnt", "auslieferung startet", "auslieferungen beginnen",
    "auslieferungen starten", "erste auslieferungen", "auslieferungsstart",
    "beginn der auslieferung", "auslieferung an kunden", "kundenauslieferung",
    # ES / FR / IT / PT
    "entregas comienzan", "entregas empiezan", "primeras entregas",
    "inicio de las entregas", "entregas a clientes",
    "livraisons débutent", "livraisons commencent", "premières livraisons",
    "début des livraisons", "livraisons aux clients",
    "consegne iniziano", "prime consegne", "inizio delle consegne",
    "entregas começam", "entregas iniciam", "primeiras entregas",
    "início das entregas",
    # NL / PL / TR
    "leveringen starten", "leveringen beginnen", "eerste leveringen",
    "start van de leveringen", "uitlevering start", "eerste uitleveringen",
    "dostawy rozpoczną", "pierwsze dostawy", "początek dostaw",
    "dostawy do klientów",
    "teslimatlar başlayacak", "teslimatlar başlıyor", "ilk teslimatlar",
    "teslimatları başlayacak",
    # JA / KO / ZH (ZH 交付 is the standard deliveries word in CN press)
    "納車開始", "納車が始まる", "納車を始める", "デリバリー開始", "引き渡し開始",
    "인도 시작", "인도를 시작", "고객 인도", "출고 시작", "인도가 시작",
    "开始交付", "启动交付", "首批交付", "交付开始", "交付开启", "交付",
    # VI / ID / TH
    "bàn giao bắt đầu", "giao xe cho khách", "bắt đầu bàn giao",
    "pengiriman dimulai", "mulai dikirim", "penyerahan ke konsumen",
    "เริ่มส่งมอบ", "ส่งมอบคันแรก",
]
_DELIVERIES_RE = re.compile(
    r"deliveries\b[^.]{0,80}\b(?:begin|begins|start|starts|commence|commences)\b"
    r"|auslieferung\b[^.]{0,60}\b(?:beginnt|startet|beginnen|starten)\b",
    re.IGNORECASE)
_LAUNCH_TERMS = [
    # EN phrases only: bare "launch" would hit "Launch Series" trims.
    "on sale", "goes on sale", "go on sale", "market launch",
    "launches in", "launches on", "launching in", "launch in", "launch on",
    "launch for", "to launch", "will launch", "set to launch",
    "sales begin", "sales start", "start of sales", "sales launch",
    "arrives in showrooms", "arrives in dealerships", "hits dealerships",
    "hits showrooms", "coming to market", "arrives on the market",
    # DE
    "marktstart", "markteinführung", "verkaufsstart", "in den verkauf",
    "kommt auf den markt", "kommt in den handel", "start in den verkauf",
    # ES / FR / IT / PT
    "lanzamiento", "a la venta", "saldrá a la venta", "llega al mercado",
    "llegada al mercado", "comercialización",
    "lancement", "commercialisation", "mise en vente", "début des ventes",
    "arrive sur le marché",
    "lancio", "in vendita", "arrivo sul mercato", "commercializzazione",
    "lançamento", "lancamento", "à venda", "chega ao mercado",
    "início das vendas",
    # NL / PL / TR
    "lancering", "marktintroductie", "verkoopstart", "in de verkoop",
    "wprowadzenie na rynek", "w sprzedaży", "premiera rynkowa",
    "debiut rynkowy",
    "lansman", "satışa sunulacak", "satışa çıkacak", "satışlar başlayacak",
    # JA / KO / ZH
    "発売開始", "販売開始", "発売",
    "출시", "시판", "판매 시작",
    "正式上市", "上市", "开售",
    # VI / ID / TH
    "mở bán", "diluncurkan", "peluncuran", "meluncur", "mulai dijual",
    "วางจำหน่าย", "เปิดขาย",
]
_PREMIERE_TERMS = [
    "unveil", "unveiling", "premiere", "debut", "reveal", "first look",
    "introduces the", "introducing the", "presentation",
    "weltpremiere", "enthüllt", "vorgestellt", "präsentiert", "debüt",
    "erstpräsentation", "vorstellung",
    "estreno", "presentación", "presentacion", "presentará", "debuta",
    "première", "présentation", "dévoile", "dévoilé", "devoile",
    "anteprima", "presentazione", "debutto", "svelato", "svelata",
    "estreia", "apresentação", "apresentacao", "revelado",
    "onthulling", "onthuld", "première", "debuut",
    "premiera", "debiut", "prezentacj",
    "tanıtım", "tanıtıldı", "tanıtılacak", "prömiyer",
    "世界初公開", "初公開", "お披露目", "デビュー",
    "최초 공개", "월드 프리미어", "공개", "데뷔",
    "全球首发", "首发", "首秀", "亮相",
    "ra mắt", "trình làng", "giới thiệu",
    "diperkenalkan", "perkenalan",
    "เปิดตัว",
]
EVENT_PHASES = ("premiere", "launch", "deliveries", "unknown")


def classify_event_phase(title: str, summary: str = "",
                         release_kind: str | None = None) -> str:
    """Event phase for a feed item (see section comment above)."""
    if release_kind in ("world_premiere", "market_premiere", "showcar"):
        return "premiere"
    text = f"{title}. {summary}"
    low = text.lower()
    if _DELIVERIES_RE.search(text) or _contains_any(low, _DELIVERIES_TERMS):
        return "deliveries"
    if _contains_any(low, _LAUNCH_TERMS):
        return "launch"
    if _contains_any(low, _PREMIERE_TERMS):
        return "premiere"
    return "unknown"


# --- Confidence (confirmed / likely / rumour) --------------------------------
# OEM press and official social channels speak for the manufacturer, so
# their announcements are "confirmed" even when they hedge. News with a
# concrete date is "likely"; rumour language in a news item makes it a
# "rumour" however concrete the date sounds. Demo entries carry null.
_RUMOUR_TERMS = [
    "reportedly", "rumour", "rumor", "rumoured", "rumored", "allegedly",
    "said to", "is said", "unconfirmed", "speculation",
    "gerücht", "gerüchten", "angeblich", "mutmaßlich", "soll angeblich",
    "según rumores", "supuestamente", "rumeur", "selon les rumeurs",
    "indiscrezioni", "si dice", "supostamente", "gerucht", "naar verluidt",
    "plotki", "podobno", "söylenti", "iddia ediliyor",
    "噂", "うわさ", "소문", "루머", "据传", "传闻", "传言",
    "tin đồn", "kabarnya", "ข่าวลือ",
]


def classify_confidence(source_type: str | None, title: str,
                        summary: str = "",
                        has_date: bool = True) -> str:
    """Confidence for a new entry from its source type + wording.

    "confirmed" for oem/social sources, "rumour" for news items with
    rumour language (or no concrete date at all), else "likely".
    Note "alleged" alone (e.g. alleged design similarities in a lawsuit
    story) is deliberately not a rumour marker."""
    if source_type in ("oem", "social"):
        return "confirmed"
    if _contains_any(f"{title}. {summary}".lower(), _RUMOUR_TERMS):
        return "rumour"
    return "likely" if has_date else "rumour"


# --- Spec extraction (details) ----------------------------------------------
# Rule-based, stdlib only, no LLM. ONLY values explicitly stated in the
# title/summary are extracted — nothing is inferred from the model name,
# the brand, or general knowledge (a "Model Y" is not an SUV until the
# text says so). PS<->kW and miles->km conversions of a stated value are
# arithmetic, not invention. Ambiguous numbers (years, screen counts,
# top speed, tariffs, fees) must not become power/seats/price: every
# numeric field requires its unit/context word right next to the number.
# Schema (extends the demo details): vehicleType (canonical EN word),
# drivetrain (code, or "BEV + PHEV" for stated variants), seats int,
# powerPs/powerKw ints, rangeKm int, price {amount, currency},
# highlights [canonical EN strings; the UI localises known ones].

_NUM = r"\d{1,3}(?:[.,\u00a0 ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_WORD_NUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
             "seven": 7, "eight": 8, "nine": 9, "zwei": 2, "drei": 3,
             "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
             "neun": 9}


def _parse_number(raw: str) -> float | None:
    """'1,001'/'1.001'/'45 000' -> 1001/45000 (thousands separators);
    '63,990' -> 63990; '7,5'/'7.5' -> 7.5 (decimal)."""
    s = raw.strip().replace("\u00a0", " ")
    if re.fullmatch(r"\d{1,3}(?:[., ]\d{3})+", s):
        return float(re.sub(r"[., ]", "", s))
    m = re.fullmatch(r"(\d{1,3}(?:[., ]\d{3})+)[.,](\d+)", s)
    if m:
        return float(re.sub(r"[., ]", "", m.group(1)) + "." + m.group(2))
    try:
        return float(s.replace(" ", "").replace(",", "."))
    except ValueError:
        return None


# Canonical vehicle type -> explicit terms (EN/DE + common ES/FR/IT/PT/NL,
# ZH). Earliest mention in title+summary wins.
_VEHICLE_TYPES = [
    ("SUV", [r"(?<![A-Za-z])SUVs?(?![A-Za-z0-9])", r"\bGeländewagen\b", r"越野车"]),
    ("Crossover", [r"\bcrossover\b"]),
    ("MPV", [r"(?<![A-Za-z])MPVs?(?![A-Za-z0-9])", r"\bminivan\b", r"\bGroßraumlimousine\b"]),
    ("Van", [r"\bvans?\b", r"\bKleintransporter\b", r"\bKastenwagen\b"]),
    ("Pickup", [r"\bpick[- ]?ups?\b", r"\bPritschenwagen\b",
                r"\bcamioneta\b"]),
    ("Convertible", [r"\bconvertible\b", r"\bcabriolet\b", r"\bcabrio\b",
                     r"\broadster\b", r"\bdescapotable\b", r"\bdécapotable\b",
                     r"\b敞篷车\b"]),
    ("Coupe", [r"\bcoupés?\b", r"\bcoupes?\b", r"\b轿跑\b"]),
    ("Wagon", [r"\bestate car\b", r"\bwagon\b", r"\bKombi\b",
               r"\bshooting brake\b", r"\bbreak\b(?=\s+(?:car|version))",
               r"\bfamiliar\b", r"\b旅行车\b"]),
    ("Hatchback", [r"\bhatchback\b", r"\bSchrägheck\b", r"\bliftback\b",
                   r"\bfastback\b", r"\b两厢\b"]),
    ("Sedan", [r"\bsedan\b", r"\bsaloon\b", r"\bLimousine\b",
               r"\bberlina\b", r"\bberline\b", r"\b轿车\b"]),
    ("Supercar", [r"\bsupercar\b", r"\bSupersportwagen\b", r"\bsuperdeportivo\b",
                  r"\bsupercarro\b", r"\bsupersportiva\b"]),
    ("Sports car", [r"\bsports car\b", r"\bSportwagen\b", r"\bdeportivo\b"]),
]


def _vehicle_type(text: str) -> str | None:
    best = None  # (position, canonical)
    for canonical, patterns in _VEHICLE_TYPES:
        for pattern in patterns:
            m = re.search(pattern, text, re.I)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), canonical)
    return best[1] if best else None


# Drivetrain codes in canonical display order. Each code needs an
# explicit term; generic "electric" only counts with a vehicle noun or
# as all-/fully/pure electric, so electric mirrors/windows don't count.
# Bare model-name "EV4" doesn't match (\bEV\b needs a word end).
_DRIVETRAINS = [
    ("REEV", [r"(?<![A-Za-z])REEV(?![A-Za-z0-9])", r"(?<![A-Za-z])EREV(?![A-Za-z0-9])", r"range[- ]extended",
              r"range extender", r"增程"]),
    ("PHEV", [r"(?<![A-Za-z])PHEVs?(?![A-Za-z0-9])", r"plug[- ]in hybrid", r"Plug-in-Hybrid",
              r"插混", r"插电混动", r"插電混動"]),
    ("FCEV", [r"(?<![A-Za-z])FCEVs?(?![A-Za-z0-9])", r"fuel cell", r"Brennstoffzelle",
              r"Wasserstoffantrieb", r"氢燃料", r"燃料电池"]),
    ("BEV", [r"(?<![A-Za-z])BEVs?(?![A-Za-z0-9])", r"battery[- ]electric", r"all[- ]electric",
             r"fully electric", r"pure electric", r"pure EV(?![A-Za-z0-9])",
             r"\belectric (?:SUV|car|vehicle|crossover|sedan|hatchback|"
             r"coupé|coupe|convertible|pickup|van|MPV|wagon|estate|"
             r"supercar|model|version|variant)\b",
             r"(?<![A-Za-z])EVs?(?![A-Za-z0-9])(?!\s*(?:charging|charger))",
             r"\bElektro[- ]?(?:auto|antrieb|fahrzeug|SUV|limousine)\b",
             r"\belektrisch\w*\s+(?:SUV|Auto|Fahrzeug|Limousine|Kombi)\b",
             r"\brein elektrisch\b", r"\bvoll(?:elektrisch| elektrisch)\b",
             r"纯电(?!续航|里程)", r"纯电动", r"电动车", r"电动汽车", r"전기차",
             r"순수 전기차",
             r"\beléctric[oa]\b", r"\bélectrique\b", r"\belettric[oa]\b",
             r"\belétric[oa]\b", r"\belektrische\b", r"\belektrisch\b"]),
    ("HEV", [r"(?<![A-Za-z])HEVs?(?![A-Za-z0-9])", r"\bhybrid(?: powertrain| drive| version|"
             r" variant| model| car| SUV)?\b", r"Hybridantrieb",
             r"Vollhybrid", r"混动", r"하이브리드", r"\bhíbrid[oa]\b",
             r"\bhybride\b", r"\bibrid[oa]\b"]),
    ("ICE", [r"\bpetrol\b", r"\bgasoline\b", r"\bdiesel\b", r"\bBenziner\b",
             r"\bVerbrenner\b", r"\bcombustion engine\b", r"燃油车",
             r"内燃机", r"\bgasolina\b", r"\bessence\b"]),
]


def _drivetrain(text: str) -> str | None:
    found = []
    rest = text
    for code, patterns in _DRIVETRAINS:
        for pattern in patterns:
            if re.search(pattern, rest, re.I):
                found.append(code)
                # Remove matched spans so "plug-in hybrid" does not also
                # count as generic HEV and 插混 not as 混动.
                rest = re.sub(pattern, " ", rest, flags=re.I)
                break
    if not found:
        return None
    order = ["BEV", "PHEV", "REEV", "HEV", "FCEV", "ICE"]
    return " + ".join(sorted(found, key=order.index))


def _seats(text: str) -> int | None:
    words = "|".join(_WORD_NUM)
    patterns = [
        rf"(?<!\d)(\d{{1,2}})[- ]?(?:seater|seats?|Sitzer|Sitze|Sitzplätze|"
        rf"座|인승|plazas|places|posti|lugares)\b",
        rf"\b({words})[- ](?:seat|seater)\b",
        rf"\b({words})sitzig",
        rf"\b(?:seats?|Sitzplätze|Sitze)\s*[:：]?\s*(\d{{1,2}})\b",
        rf"\bseating for\s+(\d{{1,2}}|{words})\b",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, re.I)
        if m:
            raw = m.group(1).lower()
            value = _WORD_NUM.get(raw) or (
                int(raw) if raw.isdigit() else None)
            if value and 2 <= value <= 15:
                return value
    return None


def _power(text: str) -> tuple[int | None, int | None]:
    """(powerPs, powerKw); one stated unit fills both (1 PS = 0.7355 kW,
    1 hp = 1.0139 PS). Charging power ("350 kW charging") is not engine
    power and is skipped."""
    ps = kw = None
    m = re.search(rf"(?<![\d.,])({_NUM})\s*(PS|hp|bhp|马力|匹|ch|cv|pk)(?![A-Za-z])", text)
    if m:
        value = _parse_number(m.group(1))
        if value and 20 <= value <= 3000:
            ps = value * 1.0139 if m.group(2) in ("hp", "bhp") else value
    for m in re.finditer(rf"(?<![\d.,])({_NUM})[-\s]?kW(?![A-Za-z])", text):
        # Charging power sits right next to its keyword; a narrow window
        # keeps "150 kW Ladeleistung, Motor 210 kW" from hiding the motor.
        window = text[max(0, m.start() - 18):m.end() + 22].lower()
        if re.search(r"charg|lad(?:e|en|ung)|schnellladen", window):
            continue
        value = _parse_number(m.group(1))
        if value and 15 <= value <= 2200:
            kw = value
            break
    if ps is not None and kw is None:
        kw = ps * 0.7355
    if kw is not None and ps is None:
        ps = kw / 0.7355
    return (round(ps) if ps else None, round(kw) if kw else None)


def _range_km(text: str) -> int | None:
    patterns = [
        (rf"\b({_NUM})\s*km\s+(?:of\s+)?(?:range|Reichweite)\b", 1.0),
        (rf"\b(?:range|Reichweite)\s+(?:of|von|bis zu|up to)?\s*"
         rf"({_NUM})\s*km\b", 1.0),
        (rf"续航(?:里程)?\s*(?:达|为|:|：)?\s*({_NUM})\s*(?:km|公里)", 1.0),
        (rf"(?<![\d.,])({_NUM})\s*(?:km|公里)\s*(?:的)?续航", 1.0),
        (rf"\b({_NUM})\s*(?:miles|mi)\s+(?:of\s+)?range\b", 1.60934),
        (rf"\brange\s+(?:of\s+)?({_NUM})\s*(?:miles|mi)\b", 1.60934),
        (rf"\bWLTP[^0-9]{{0,20}}({_NUM})\s*km\b", 1.0),
    ]
    for pattern, factor in patterns:
        m = re.search(pattern, text, re.I)
        if m:
            value = _parse_number(m.group(1))
            if value and 30 <= value * factor <= 3000:
                return round(value * factor)
    return None


_CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "CNY", "元": "CNY",
               "USD": "USD", "EUR": "EUR", "GBP": "GBP", "CNY": "CNY",
               "RMB": "CNY", "JPY": "JPY", "Euro": "EUR", "Dollar": "USD"}


def _price(text: str) -> dict | None:
    """Stated list price only. Price-context phrases ("lists at",
    "priced from", "ab", "Preis") beat a bare amount, so a rounded
    headline price loses to the exact list price; fees, tariffs and
    "N more than" deltas never count. Bare amounts must be car-sized
    (>= 2500) so a destination fee is not a price."""
    amount = rf"({_NUM})\s*(万)?\s*(k)?"
    symbol = r"(\$|€|£|¥)"
    code = r"(USD|EUR|GBP|CNY|RMB|JPY|Euro|Dollar|€|\$|£|¥)"
    candidates = []  # (priority, position, amount, currency)
    patterns = [
        # (regex, priority, groups: amount, wan, k, currency)
        (rf"\b(?:lists? at|priced (?:at|from)|starting at|starts at|"
         rf"price(?:d)? (?:at|from)|from|ab|Preis(?:e)? (?:ab|von)|"
         rf"售价|价格)\s*(?:of\s+)?{symbol}\s*{amount}", 0),
        (rf"\b(?:lists? at|priced (?:at|from)|starting at|starts at|"
         rf"from|ab)\s+{amount}\s*{code}(?![A-Za-z])", 0),
        (rf"\b(?:costs?|kostet|priced at)\s+{symbol}\s*{amount}", 1),
        (rf"{symbol}\s*{amount}", 2),
        (rf"(?<![\d.,]){amount}\s*{code}(?![A-Za-z])", 2),
        (rf"(?<![\d.,]){amount}\s*元", 2),
    ]
    for pattern, priority in patterns:
        for m in re.finditer(pattern, text, re.I):
            groups = list(m.groups())
            # Normalise group order across the pattern shapes: either
            # (currency-symbol, amount, wan, k) or (amount, wan, k,
            # currency-code?) — the 元 shape has no currency group.
            if groups and groups[0] in _CURRENCIES:
                currency = _CURRENCIES[groups[0]]
                raw, wan, k = groups[1], groups[2], groups[3]
            else:
                raw, wan, k = groups[0], groups[1], groups[2]
                currency = _CURRENCIES.get(groups[3]) \
                    if len(groups) > 3 else "CNY"
            value = _parse_number(raw)
            if value is None or currency is None:
                continue
            if wan:
                value *= 10000
            if k:
                value *= 1000
            after = text[m.end():m.end() + 30].lower()
            before = text[max(0, m.start() - 30):m.start()].lower()
            if re.match(r"\s*(?:more|less|fee|tariff|discount|off\b)", after):
                continue
            if re.search(r"(?:fee|tariff|zoll|gebühr)\s*(?:of\s*)?$", before):
                continue
            if priority == 2 and value < 2500:
                continue
            if not (1000 <= value <= 10_000_000):
                continue
            candidates.append((priority, m.start(), value, currency))
    if not candidates:
        return None
    _prio, _pos, value, currency = min(candidates)
    if abs(value - round(value)) < 0.01:
        value = int(round(value))
    return {"amount": value, "currency": currency}


def _highlights(text: str) -> list[str]:
    found = []
    m = re.search(r"\bLevel\s*([23])(\+)?", text)
    if m:
        found.append(f"Level {m.group(1)}{m.group(2) or ''} autonomy")
    if re.search(r"\blidar\b|激光雷达", text, re.I):
        found.append("LiDAR")
    m = re.search(r"\bAI\s+(cockpit|assistant|chip|features?)\b", text)
    if m:
        found.append(f"AI {m.group(1)}")
    elif re.search(r"\bAI\b|artificial intelligence|人工智能", text):
        found.append("AI")
    if re.search(r"\b800\s*(?:V\b|-volt|volt|Volt|voltios|伏)", text):
        found.append("800V architecture")
    words = "|".join(_WORD_NUM)
    m = re.search(rf"\b(\d{{1,2}}|{words})\s+(?:screens|displays)\b",
                  text, re.I)
    if m:
        raw = m.group(1).lower()
        count = _WORD_NUM.get(raw) or int(raw)
        if count >= 2:
            found.append(f"{count} screens")
    m = re.search(rf"\blimited to\s+({_NUM})\s+(?:units|cars|examples)\b",
                  text, re.I) or re.search(
        rf"\blimitiert auf\s+({_NUM})\s+(?:Stück|Exemplare)\b", text, re.I) \
        or re.search(rf"限量\s*({_NUM})\s*台", text)
    if m:
        value = _parse_number(m.group(1))
        if value:
            found.append(f"Limited to {int(value)} units")
    if re.search(r"battery[- ]swap|换电", text, re.I):
        found.append("Battery swap")
    if re.search(r"\ball[- ]wheel drive\b|(?<![A-Za-z])AWD(?![A-Za-z0-9])|\bAllrad", text, re.I):
        found.append("All-wheel drive")
    return found[:4]


def extract_details(title: str, summary: str = "") -> dict | None:
    """Explicit specs from title+summary, or None when the text states
    none. Only filled fields are present (highlights only if non-empty)."""
    text = f"{title}. {summary}".strip()
    details: dict = {}
    if (value := _vehicle_type(text)):
        details["vehicleType"] = value
    if (value := _drivetrain(text)):
        details["drivetrain"] = value
    if (value := _seats(text)) is not None:
        details["seats"] = value
    power_ps, power_kw = _power(text)
    if power_ps is not None:
        details["powerPs"] = power_ps
    if power_kw is not None:
        details["powerKw"] = power_kw
    if (value := _range_km(text)) is not None:
        details["rangeKm"] = value
    if (value := _price(text)) is not None:
        details["price"] = value
    if (value := _highlights(text)):
        details["highlights"] = value
    return details or None


def crawl(sources: list[dict], state: dict, delay: float = 2.0,
          translate_fn=translate.translate_text,
          og_image_fn=fetch_og_image) -> tuple[list[dict], dict]:
    """Returns (new release entries, updated state)."""
    seen: set[str] = set(state.get("seenHashes", []))
    feed_cache: dict = state.get("feeds", {})
    new_entries = []
    enabled = [s for s in sources if s.get("enabled") and s.get("feedUrl")]
    print(f"{len(enabled)} enabled source(s) with verified feeds "
          f"({len(sources)} registered in total).")
    for i, source in enumerate(enabled):
        label = source.get("name") or source["brand"]
        if i:
            time.sleep(delay)  # polite pacing between hosts/requests
        url = source["feedUrl"]
        try:
            body, cache_entry = fetch(url, feed_cache.get(url, {}))
        except Exception as e:  # one bad source must not kill the run
            print(f"  ! {label}: fetch failed ({e}); skipping")
            continue
        feed_cache[url] = cache_entry
        if body is None:
            print(f"  = {label}: unchanged (304)")
            continue
        try:
            # Cap per feed: some press feeds carry 1000+ archive items;
            # feeds are newest-first, daily runs only need the head.
            items = parse_feed(body)[:60]
        except ET.ParseError as e:
            print(f"  ! {label}: feed parse failed ({e}); skipping")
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
                # Brand must be prominent (title / summary lead); a brand
                # mentioned only in passing must not claim the entry.
                detected = detect_brand_prominent(
                    item["title"], item["summary"], sources)
                if not detected:
                    continue  # outlet is not a brand; unknown maker -> skip
                brand, brand_country = detected
            else:
                # "oem" press feeds and "social" channels (official YouTube
                # etc.) speak for their own brand: attribute directly,
                # never via detect_brand (a rival mentioned in the text
                # must not steal the entry).
                brand, brand_country = source["brand"], source["country"]
            fresh += 1
            release_kind, market = classify_release(
                item["title"], item["summary"], source.get("country"))
            image_url = press_image(source, item)
            image_credit_url = None
            if not image_url and og_image_fn is not None:
                # Feed declared no image (typical for OEM press feeds):
                # one polite fetch of the official press page for its
                # og:image. News sources never reach this (fetch_og_image
                # gates on type + official domain).
                image_url = og_image_fn(source, item)
                if image_url:
                    image_credit_url = item["link"]
            entry = {
                "id": f"crawl-{h[:12]}",
                "brand": brand,
                "brandCountry": brand_country,
                "model": model_from_title(item["title"], brand, item["summary"]),
                "releaseDate": release_date,
                # Press image only from OEM press / official YouTube
                # feeds (press_image); news photos are never hotlinked.
                "imageUrl": image_url,
                "imageSource": (source.get("brand") or label)
                               if image_url else None,
                # Official press page the photo came from (attribution
                # link in the detail view); None for feed-declared images.
                "imageCreditUrl": image_credit_url,
                "logoUrl": None,
                "source": {"name": label, "url": item["link"]},
                # All sources reporting this release; duplicate merging
                # (dedupe_releases) appends here, "source" stays primary.
                "sources": [{"name": label, "url": item["link"]}],
                "isDemo": False,
                "releaseKind": release_kind,  # world/market premiere, showcar
                "market": market,  # {code, label} for market premieres
                "eventPhase": classify_event_phase(
                    item["title"], item["summary"], release_kind),
                "confidence": classify_confidence(
                    source.get("type"), item["title"], item["summary"],
                    has_date=bool(release_date)),
                "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                # Explicit specs stated in title/summary only.
                "details": extract_details(item["title"], item["summary"]),
            }
            # Description in EN+DE, translated once here (server-side);
            # the frontend only renders the selected UI language.
            original = f"{item['title']}. {item['summary']}".strip()
            source_lang = translate.detect_language(original, source.get("language"))
            entry["description"] = translate.build_description(
                entry, original, source_lang, translate_fn)
            if entry["description"]["method"] == "template":
                entry["description"]["attempts"] = 1  # retried on later runs
            new_entries.append(entry)
        print(f"  + {label}: {len(items)} items, {fresh} new release candidate(s)")
    state = {"seenHashes": sorted(seen), "feeds": feed_cache}
    return new_entries, state


def load_blocklist(path: Path) -> set[str]:
    """Ids of editorially removed entries (backend/blocklist.json).

    Crawler state is not persisted between GitHub Actions runs, so without
    this list the next crawl would re-add every removed false positive.
    Missing file -> empty set; entries may be plain ids or {"id": ...}."""
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    blocked = data.get("blocked", []) if isinstance(data, dict) else data
    return {b["id"] if isinstance(b, dict) else b for b in blocked}


# --- Duplicate merging -------------------------------------------------------
# The same release reported by several outlets must become ONE entry with
# all sources collected. Same release = same brand + same/similar model
# (case/punctuation/spacing-insensitive: "Ti 7" == "Ti7") + overlapping
# release period + same releaseKind + same market code + compatible
# eventPhase. Different markets (BYD Ti7 KR vs AU), world vs market
# premiere, and premiere vs deliveries are NOT duplicates.
# Demo entries never merge (editorial placeholders, removed as a block).

def _normalize_name(text: str) -> str:
    return "".join(c for c in (text or "").lower() if c.isalnum())


def _canonical_brand(brand: str) -> str:
    return _normalize_name(BRAND_ALIASES.get((brand or "").lower(), brand))


def _normalize_model(brand: str, model: str) -> str:
    norm = _normalize_name(model)
    # Older extractions could glue rumour adverbs onto the model
    # ("Ti7 reportedly"); they are wording, not part of the name.
    for word in ("reportedly", "allegedly", "rumoured", "rumored"):
        if norm.endswith(word) and len(norm) > len(word):
            norm = norm[:-len(word)]
    brand_norm = _canonical_brand(brand)
    if brand_norm and norm.startswith(brand_norm) and len(norm) > len(brand_norm):
        norm = norm[len(brand_norm):]  # "BYD Ti7" == "Ti 7"
    return norm


def _period(entry: dict) -> tuple[str, str] | None:
    date = entry.get("releaseDate") or {}
    start = date.get("start")
    return (start, date.get("end") or start) if start else None


def is_duplicate(a: dict, b: dict) -> bool:
    """Same release reported twice? (See section comment above.)"""
    if a.get("isDemo") or b.get("isDemo"):
        return False
    if _canonical_brand(a.get("brand", "")) != _canonical_brand(b.get("brand", "")):
        return False
    model_a = _normalize_model(a.get("brand", ""), a.get("model", ""))
    if not model_a or model_a != _normalize_model(b.get("brand", ""),
                                                  b.get("model", "")):
        return False
    if a.get("releaseKind") != b.get("releaseKind"):
        return False
    # A premiere and the later start of deliveries are different events;
    # "unknown"/missing phase does not distinguish, so it never blocks.
    phase_a, phase_b = a.get("eventPhase"), b.get("eventPhase")
    if phase_a not in (None, "unknown") and phase_b not in (None, "unknown") \
            and phase_a != phase_b:
        return False
    if (a.get("market") or {}).get("code") != (b.get("market") or {}).get("code"):
        return False
    period_a, period_b = _period(a), _period(b)
    if not period_a or not period_b:
        return False
    return period_a[0] <= period_b[1] and period_b[0] <= period_a[1]


def _entry_sources(entry: dict) -> list[dict]:
    sources = entry.get("sources") or (
        [entry["source"]] if entry.get("source") else [])
    return [dict(s) for s in sources if s]


_CONFIDENCE_RANK = {None: 0, "rumour": 1, "likely": 2, "confirmed": 3}
_PRECISION_RANK = {"day": 6, "month": 5, "quarter": 4, "season": 3,
                   "part_of_year": 3, "half": 2, "year": 1}


def _merge_pair(primary: dict, other: dict) -> dict:
    """Fold `other` into `primary` (mutated): richest fields win,
    sources are collected, earliest createdAt is kept, the primary's
    id/model/source stay stable for links and the blocklist."""
    seen = {(s.get("name"), s.get("url")) for s in _entry_sources(primary)}
    sources = _entry_sources(primary)
    for source in _entry_sources(other):
        if (source.get("name"), source.get("url")) not in seen:
            sources.append(source)
            seen.add((source.get("name"), source.get("url")))
    if sources:
        primary["sources"] = sources
        primary["source"] = sources[0]  # singular field kept for compat
    def desc_score(entry):
        desc = entry.get("description") or {}
        return ((2 if desc.get("method") == "manual" else 0),
                len(desc.get("en") or "") + len(desc.get("de") or ""))
    if desc_score(other) > desc_score(primary):
        primary["description"] = copy.deepcopy(other.get("description"))
    def details_score(entry):
        details = entry.get("details")
        return len(json.dumps(details, ensure_ascii=False)) \
            if isinstance(details, dict) and details else 0
    if details_score(other) > details_score(primary):
        primary["details"] = copy.deepcopy(other.get("details"))
    # Most precise date wins (day beats quarter); ties keep the primary's.
    rank = lambda e: _PRECISION_RANK.get(  # noqa: E731
        (e.get("releaseDate") or {}).get("precision"), 0)
    if rank(other) > rank(primary):
        primary["releaseDate"] = copy.deepcopy(other["releaseDate"])
    if _CONFIDENCE_RANK.get(other.get("confidence"), 0) \
            > _CONFIDENCE_RANK.get(primary.get("confidence"), 0):
        primary["confidence"] = other.get("confidence")
    for field in ("logoUrl", "brandCountry", "market"):
        if not primary.get(field) and other.get(field):
            primary[field] = copy.deepcopy(other[field])
    # Image and its attribution always travel together.
    if not primary.get("imageUrl") and other.get("imageUrl"):
        primary["imageUrl"] = other["imageUrl"]
        primary["imageSource"] = other.get("imageSource")
        primary["imageCreditUrl"] = other.get("imageCreditUrl")
    # A known phase beats "unknown"/missing on the primary.
    if primary.get("eventPhase") in (None, "unknown") \
            and other.get("eventPhase") not in (None, "unknown"):
        primary["eventPhase"] = other["eventPhase"]
    created = [e["createdAt"] for e in (primary, other) if e.get("createdAt")]
    if created:
        primary["createdAt"] = min(created)
    return primary


def dedupe_releases(releases: list[dict]) -> tuple[list[dict], int]:
    """Merge duplicate releases; returns (deduped, number merged away).
    Earlier entries are primary (existing data before new crawl results),
    so ids and editorial fixes stay stable."""
    kept: list[dict] = []
    merged = 0
    for entry in releases:
        entry = copy.deepcopy(entry)
        match = next((k for k in kept if is_duplicate(k, entry)), None)
        if match is None:
            kept.append(entry)
        else:
            _merge_pair(match, entry)
            merged += 1
    return kept, merged


def merge(existing: dict, new_entries: list[dict],
          blocked_ids: set[str] | None = None) -> dict:
    blocked = blocked_ids or set()
    by_id = {r["id"]: r for r in existing.get("releases", [])
             if r["id"] not in blocked}
    for entry in new_entries:  # manual/demo entries are never overwritten
        if entry["id"] not in blocked:
            by_id.setdefault(entry["id"], entry)
    # Backfill eventPhase on entries that predate the field, derived from
    # the stored original announcement + releaseKind (demo originals are
    # just a date phrase, so they honestly land on "unknown").
    for entry_id, entry in list(by_id.items()):
        if entry.get("eventPhase") is None:
            original = (entry.get("description") or {}).get("original", "")
            phase = classify_event_phase(original, "",
                                         entry.get("releaseKind"))
            rebuilt = {}
            for key, value in entry.items():
                if key == "eventPhase":
                    continue  # re-inserted below, after "market"
                rebuilt[key] = value
                if key == "market":
                    rebuilt["eventPhase"] = phase
            rebuilt.setdefault("eventPhase", phase)
            by_id[entry_id] = rebuilt
    # Backfill explicit specs (details) on real entries that predate
    # extraction, from their stored original announcement. Editorial /
    # demo details are never overwritten; entries whose text states no
    # specs honestly stay null. Press images backfill only from a stored
    # YouTube watch URL (thumbnail derivation, no article scraping) —
    # Existing entries are NOT re-fetched here (backfill is editorial);
    # new OEM entries get og:image at crawl time (fetch_og_image).
    for entry in by_id.values():
        if entry.get("isDemo"):
            continue
        if not entry.get("details"):
            original = (entry.get("description") or {}).get("original", "")
            if original:
                entry["details"] = extract_details(original)
        if not entry.get("imageUrl"):
            thumb = youtube_thumbnail((entry.get("source") or {}).get("url"))
            if thumb:
                entry["imageUrl"] = thumb
                entry["imageSource"] = (entry.get("source") or {}).get("name")
        if "imageSource" not in entry or "imageCreditUrl" not in entry:
            # keep key order: imageUrl, imageSource, imageCreditUrl
            rebuilt = {}
            for key, value in entry.items():
                if key in ("imageSource", "imageCreditUrl"):
                    continue
                rebuilt[key] = value
                if key == "imageUrl":
                    rebuilt["imageSource"] = entry.get("imageSource")
                    rebuilt["imageCreditUrl"] = entry.get("imageCreditUrl")
            rebuilt.setdefault("imageSource", None)
            rebuilt.setdefault("imageCreditUrl", None)
            entry.clear()
            entry.update(rebuilt)
    deduped, merged_count = dedupe_releases(list(by_id.values()))
    if merged_count:
        print(f"Duplicate merging: {merged_count} entr"
              f"{'y' if merged_count == 1 else 'ies'} merged into existing "
              "releases (sources collected).")
    releases = sorted(deduped,
                        key=lambda r: (r["releaseDate"]["start"], r["brand"], r["model"]))
    # Regenerate the file note so it can never go stale (e.g. still claim
    # demo data after the demo entries were removed on 2026-12-26; they
    # live on only as backend/tests/fixtures/demo_releases.json).
    if any(r.get("isDemo") for r in releases):
        note = ("Contains demo entries (isDemo=true, illustrative only, not "
                "verified announcements); real entries (isDemo=false) carry "
                "a source link.")
    else:
        note = ("Real entries only: every entry has isDemo=false and a "
                "source link. Demo entries were removed on 2026-12-26 and "
                "are kept only as a test fixture "
                "(backend/tests/fixtures/demo_releases.json).")
    return {**existing, "schemaVersion": existing.get("schemaVersion", 1),
            "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": note, "releases": releases}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent.parent
    ap.add_argument("--sources", default=str(root / "backend" / "sources.json"))
    ap.add_argument("--output", default=str(root / "data" / "releases.json"))
    ap.add_argument("--state", default=str(root / "backend" / ".cache" / "state.json"))
    ap.add_argument("--blocklist", default=str(root / "backend" / "blocklist.json"))
    ap.add_argument("--dry-run", action="store_true", help="fetch/parse but write nothing")
    args = ap.parse_args()

    sources = json.loads(Path(args.sources).read_text(encoding="utf-8"))["sources"]
    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    translate_fn = (lambda *a: None) if args.dry_run else translate.translate_text
    new_entries, state = crawl(sources, state, translate_fn=translate_fn,
                               og_image_fn=None if args.dry_run else fetch_og_image)

    output_path = Path(args.output)
    existing = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() \
        else {"schemaVersion": 1, "releases": []}
    merged = merge(existing, new_entries, load_blocklist(Path(args.blocklist)))
    if not args.dry_run:
        # Backfill/retry descriptions for older entries (cached in the
        # data file; template fallbacks get a few retries across runs).
        calls = translate.enrich_descriptions(merged["releases"], sources)
        if calls:
            print(f"Description translation calls this run: {calls}")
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
