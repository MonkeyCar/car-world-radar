#!/usr/bin/env python3
"""Car World Radar crawler — server-side only, deliberately low-frequency.

Design goals (see README):
- Runs at most once a day (GitHub Actions cron) — never triggered by users.
- Only fetches sources in sources.json that are enabled AND have a verified
  feedUrl (RSS/Atom) or a verified HTML/JSON press adapter (see
  parse_adapter_items; Timo approved 2026-12-28 for OEM/JV press pages
  without RSS). Adapters read headlines/links/dates only, once a day,
  honour robots.txt, and never bypass bot walls or logins. Everything
  else is just a curated registry entry.
- Conditional requests (ETag / If-Modified-Since) + content-hash dedupe:
  unchanged feeds/items cost no parsing, no LLM tokens, nothing.
- Polite: identifiable User-Agent, >=2s between requests, one pass, no retries
  hammering (single attempt per source per run).
- Keyword filter for release/premiere/launch language (EN/DE/ES/FR/IT/PT/
  NL/PL/TR/JA/KO/ZH/VI/ID/TH/AR/FA) before any date parsing; date parsing is
  rule-based (date_normalizer.py).
  The optional LLM fallback is off by default and only sees unresolvable
  snippets, with on-disk caching (llm_fallback.py).
- Merges into data/releases.json, preserving manual/demo entries untouched.

Stdlib only. Usage:
    python3 backend/crawler.py [--dry-run] [--sources PATH] [--output PATH]
"""
from __future__ import annotations

import argparse
import calendar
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
from date_normalizer import normalize_arabic_script, normalize_date  # noqa: E402
import llm_fallback  # noqa: E402
import translate  # noqa: E402

USER_AGENT = "CarWorldRadar/0.1 (+https://github.com/; release-date aggregator; contact via repo issues)"
KEYWORDS = [
    # English (incl. YouTube premiere-video titles)
    "premiere", "world premiere", "global debut", "debut", "launch",
    "launches", "launching", "release date", "unveil", "unveiling",
    "revealed", "reveal", "reveals", "the reveal", "first look", "coming soon",
    "coming in", "announces new",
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
    "ra mắt", "giới thiệu", "mở bán", "发布", "推出", "trình làng",
    # Indonesian
    "meluncur", "diluncurkan", "peluncuran", "diperkenalkan", "dirilis",
    "rilis",
    # Thai
    "เปิดตัว", "วางจำหน่าย", "เปิดให้จอง",
    # Czech / Slovak
    "premiér", "představení", "uvedení na trh", "uvedení",
    # Greek
    "πρεμιέρα", "παρουσίαση", "λανσάρισμα", "κυκλοφορία",
    # Romanian
    "premieră", "lansare", "prezentare", "debut",
    # Russian
    "премьера", "дебют", "представили", "представит", "представление",
    "выходит", "выйдет", "готовится к премьере", "старт продаж",
    "поступит в продажу", "начало продаж",
    # Swedish
    "premiär", "världspremiär", "lansering", "lanseras", "avtäckning",
    "kommer nästa år", "säljstart",
    # FR/IT/ES "2027 novelties" roundups (Motor1 format)
    "nouveautés", "nouveautes", "novità", "novita", "novedades",
    "à venir", "in arrivo", "en camino",
    # ZH pre-launch / upcoming phrasing
    "即将上市", "即将发布", "即将亮相", "开启预售", "预售开启", "新车发布",
    "新车上市", "将于", "官图发布", "实车曝光", "谍照",
    # JA/KO upcoming phrasing
    "発売予定", "登場予定", "출시 예정", "공개 예정", "사전 공개",
    # Arabic (Saudi/Gulf/Egypt/Maghreb; script variants folded by
    # normalize_arabic_script, so ي/ك and ی/ک spellings both match)
    "إطلاق", "تطلق", "يطلق", "أطلقت", "تدشين", "تدشن", "يدشن",
    "الكشف عن", "كشفت عن", "كشف النقاب", "إزاحة الستار",
    "الظهور الأول", "عرض لأول مرة", "طرح", "يُطرح", "تُطرح",
    "تقديم", "تصل إلى الأسواق", "قادمة", "تدخل السوق", "بدء البيع",
    "فتح باب الحجز", "الحجز المسبق", "بدء التسليم", "تسليم العملاء",
    "وصلت إلى الأسواق", "إطلاق رسمي", "تدشين رسمي",
    # Persian (Iran; ZWNJ folded to space, so پیش‌فروش = پیش فروش)
    "رونمایی", "پرده برداری", "عرضه", "معرفی شد", "معرفی می شود",
    "به بازار آمد", "به بازار می آید", "ورود به بازار", "آغاز فروش",
    "پیش فروش", "تحویل به مشتریان", "آغاز تحویل", "عرضه به بازار",
    "تحویل خودرو", "تحویل مشتریان",
    "رونمایی از", "معرفی خودرو", "معرفی",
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
    """Collect press-image candidates from a page: og:image/twitter:image
    meta (with declared dimensions) and large <img> press photos.

    Motif quality (Timo 2026-12-26): the car should be clearly
    recognisable, so candidates are scored — large landscape images win,
    logos/icons/sprites and tiny thumbnails lose. og:image is normally
    the press hero shot, but some pages declare a small/logo og:image
    while the article body carries the real press photo in an <img>."""

    def __init__(self):
        super().__init__()
        # (score, order, url); higher score wins, earlier order breaks ties
        self.candidates: list[tuple[float, int, str]] = []
        self._order = 0
        self._pending_og: dict | None = None

    # Motif penalties (Timo 2026-12-28): a person in the foreground, a
    # fleet/shipment row, a stage/audience shot or a pure teaser/badge
    # crop hides the car. Filename/alt heuristics only — when such an
    # image is the ONLY candidate it still wins (penalty, not ban),
    # but any clean single-car shot outranks it.
    _MOTIF_PENALTIES = (
        (("ceo", "executive", "portrait", "people", "person", "audience",
          "crowd", "stage", "unveil", "presentation", "speaker",
          "media_contact", "media-contacts"), 60),
        (("fleet", "shipment", "arrived", "arrival", "port-", "harbour",
          "harbor", "lineup", "line-up", "row-of", "transport"), 55),
        (("teaser", "silhouette", "badge", "emblem", "wordmark",
          "detail-crop", "closeup", "close-up"), 50),
    )

    def _add(self, url: str, base_score: float,
             width: int | None = None, height: int | None = None,
             alt: str = ""):
        if not url or url.startswith("data:"):
            return
        name = (url + " " + (alt or "")).lower()
        if any(w in name for w in ("logo", "icon", "sprite", "favicon",
                                   "avatar", "placeholder", "tracking",
                                   "nav-", "nav_", "/nav/", "header",
                                   "footer", "menu", "lingxi")):
            return  # never a press photo of the car
        score = base_score
        if any(w in name for w in ("upload", "/article", "press")):
            score += 15  # article-body upload, not site chrome
        if ".gif" in name or "banner" in name:
            score -= 45  # animated banner, not a press photo
        for words, penalty in self._MOTIF_PENALTIES:
            if any(w in name for w in words):
                score -= penalty
        if width:
            score += min(width, 2400) / 100.0  # bigger is better, capped
            if width < 400:
                score -= 30  # thumbnail, car not recognisable
        if width and height:
            if width >= height * 1.2:
                score += 10  # landscape hero motif
            elif height > width * 1.2:
                score -= 10  # portrait crop
        self._order += 1
        self.candidates.append((score, -self._order, url))

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            content = a.get("content", "").strip()
            if key in ("og:image", "og:image:url", "og:image:secure_url"):
                if self._pending_og:
                    self._flush_og()
                self._pending_og = {"url": content, "width": None,
                                    "height": None}
            elif key in ("og:image:width", "og:image:height") \
                    and self._pending_og is not None:
                if content.isdigit():
                    self._pending_og[key.rsplit(":", 1)[-1]] = int(content)
            elif key in ("twitter:image", "twitter:image:src") and content:
                self._add(content, 80)
            return
        # Gallery covers are often CSS background images, not <img>
        # (Stellantis NA media site: the Charger press-kit page has no
        # og:image and no body <img>, only a libraryImages background
        # on the gallery tile — Timo 2026-12-28). Score below og:image
        # and sized body photos, above unknown-size <img>.
        style = a.get("style", "")
        if "background" in style:
            for bg in re.findall(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)",
                                 style):
                self._add(bg.strip(), 50, alt=a.get("alt", ""))
        if tag == "img":
            # Largest srcset candidate wins; width attr is the fallback.
            src, width = a.get("src", "").strip(), None
            for part in (a.get("srcset") or "").split(","):
                bits = part.strip().split()
                if len(bits) == 2 and bits[1].endswith("w") \
                        and bits[1][:-1].isdigit():
                    if width is None or int(bits[1][:-1]) > width:
                        src, width = bits[0], int(bits[1][:-1])
            if width is None and (a.get("width") or "").isdigit():
                width = int(a["width"])
            height = int(a["height"]) if (a.get("height") or "").isdigit() \
                else None
            # Body press photos only when plausibly large; unknown size
            # scores below any og:image so the hero shot stays preferred.
            if src and (width is None or width >= 600):
                self._add(src, 60 if width else 40, width, height,
                          a.get("alt", ""))

    def _flush_og(self):
        og, self._pending_og = self._pending_og, None
        if og and og["url"]:
            self._add(og["url"], 100, og["width"], og["height"])

    def close(self):
        super().close()
        if self._pending_og:
            self._flush_og()


def extract_og_image(html_text: str, base_url: str) -> str | None:
    """Best press image of a page (see _OgImageParser scoring), absolute."""
    parser = _OgImageParser()
    try:
        parser.feed(html_text or "")
        parser.close()
    except Exception:
        return None
    for _score, _order, content in sorted(parser.candidates, reverse=True):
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
    # Press adapters may live on a different official domain than the
    # homepage (BMW Brilliance -> newsroom.bmwgroup.com APAC zh).
    adapter_url = (source.get("adapter") or {}).get("url") or ""
    host = urllib.parse.urlparse(adapter_url).hostname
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
            body = resp.read(1_500_000)  # head + article images; cap the download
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


# --- Multi-step photo resolver (2026-12-28, Timo) ---------------------------
# Feed/og images alone left most near/past releases photo-less even though
# launched cars have press material everywhere. Resolver steps for an
# entry without a (good) photo, official/CC only, credit always set:
#   1. adapter cover / official og:image (backfill_press_photos above)
#   2. official-domain image embedded in the entry's source article
#      (news articles often embed the OEM press shot from the OEM CDN;
#      only the OEM-hosted file is taken, never the outlet's own photo)
#   3. Wikimedia Commons intitle search "Brand Model" (CC/PD only,
#      filename must name brand AND model; positive model-year
#      evidence in filename/caption/categories required, taken/
#      upload dates and generation keywords must not contradict
#      the release year — see _photo_year_reasons)
#   4. Wikipedia infobox image of the "Brand Model" article (same
#      evidence checks on the file's Commons metadata)
# Motif scoring rejects logo/interior/steering/badge/teaser/silhouette
# filenames; a suspect existing photo is re-resolved and replaced only
# when a better candidate is found.
_PHOTO_SUSPECT_TERMS = ("default-og", "default_og", "placeholder",
                        "logo", "interior", "steering", "dashboard",
                        "badge", "teaser", "silhouette", "fleet",
                        "audience", "stage", "people", "portrait",
                        "wordmark", "emblem", "close-up", "closeup")
_PHOTO_GOOD_TERMS = ("front", "exterior", "3/4", "three-quarter")


def _photo_motif_suspect(url: str | None) -> bool:
    name = urllib.parse.unquote(
        urllib.parse.urlparse(url or "").path).lower()
    return any(term in name for term in _PHOTO_SUSPECT_TERMS)


def _fetch_json(url: str, timeout: float = 20.0):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read(2_000_000).decode(
                "utf-8", "replace"))
    except Exception:
        return None


_FACELIFT_PHOTO_TERMS = ("facelift", "updated", "revised", "refresh",
                         "new-", "new_", " mk2", "mark 2", "series 2",
                         "phase 2", "lci")


def _photo_years(text: str) -> list[int]:
    years = [int(y) for y in re.findall(
        r"(?<!\d)(?:19|20)\d\d(?!\d)", text or "")]
    short = re.match(r"file:(1[89]|2[0-2])[_ ]", (text or "").lower())
    if short:
        years.append(2000 + int(short.group(1)))
    return years


def _release_year(entry: dict) -> int | None:
    start = (entry.get("releaseDate") or {}).get("start") or ""
    match = re.match(r"(\d{4})", start)
    return int(match.group(1)) if match else None


_PHOTO_MONTH_WORDS = (
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december", "jan",
    "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct",
    "nov", "dec")


def _photo_model_years(text: str, brand: str = "",
                       model: str = "") -> list[int]:
    """Model years stated in a Commons filename/caption/category
    (Timo 2026-12-28, strengthened same day): Commons names carry
    the model year ("2024 Hyundai Santa Fe", "Hyundai Creta
    (2026)", "MY2027 ...", "2027 model", "Lancia Gamma ... 2026.jpg",
    category "2026 Toyota Corolla" / "2026 automobiles").
    Photo-taken/upload dates (20260913, DSC_2532 2025, "April 7,
    2025", "Apr 2026", "Autoschau 2025") are NOT model years and
    are handled separately — a 2026-dated photo of the old Corolla
    generation is not evidence for the 2027 car."""
    text = urllib.parse.unquote(
        re.sub(r"<[^>]+>", " ", text or "")).replace("_", " ")
    years = []
    for pat in (r"(?:^|file:|category:)\s*((?:19|20)\d\d)\b(?![-/]\d)",
                r"/(?:\d+px-)?((?:19|20)\d\d)[_ ]",
                r"\(((?:19|20)\d\d)\)",
                r"\bMY\s?((?:19|20)\d\d)\b",
                r"\b((?:19|20)\d\d)\s+(?:model|model year)\b",
                r"\bmodel year\s+((?:19|20)\d\d)\b",
                r"\b((?:19|20)\d\d)\s*款",
                r"\b((?:19|20)\d\d)\s+(?:automobiles|cars)\b",
                r"['\u2019](1[0-9]|2[0-9])\b"):
        years += [int(y) if len(y) == 4 else 2000 + int(y)
                  for y in re.findall(pat, text, re.IGNORECASE)]
    # Year adjacent to the brand/model name in a caption/category:
    # "A 2026 Toyota Corolla sedan ...", "2027 Zeekr 7X ...".
    tokens = [t for t in re.split(r"[^a-z0-9]+",
                                  f"{brand} {model}".lower())
              if len(t) >= 2]
    for token in tokens:
        years += [int(y) for y in re.findall(
            rf"\b((?:19|20)\d\d)[_ ]+(?:the[_ ]+)?{re.escape(token)}\b"
            r"(?![-/]\d)", text, re.IGNORECASE)]
    # Trailing year in a filename ("..._Integrale_2026.jpg",
    # "..._view_2026_dllu.jpg", "..._2026_front.jpg") — but not a
    # month/show year ("..._May_2026.jpg", "Autoschau_2025_DSC...").
    for pat in (r"[_ ]((?:19|20)\d\d)(?:[_ ][A-Za-z]+)?"
                r"\.(?:jpe?g|png)\b",
                r"[_ ]((?:19|20)\d\d)[_ ]"
                r"(?:front|rear|side|exterior|profile)\b"):
        for match in re.finditer(pat, text, re.IGNORECASE):
            before = [w.lower() for w in
                      re.findall(r"[A-Za-z]+", text[:match.start()])]
            prev = before[-1] if before else ""
            # "... Mobility Show Kansai 2025.jpg" is a show year,
            # not a model year, however many words intervene.
            if prev not in _PHOTO_MONTH_WORDS and not any(
                    w in ("show", "salon", "messe", "autoschau",
                          "iaa", "summit", "expo")
                    for w in before[-5:]):
                years.append(int(match.group(1)))
    return list(dict.fromkeys(years))


_ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "eleventh": 11, "twelfth": 12, "thirteenth": 13,
    "fourteenth": 14, "fifteenth": 15, "sixteenth": 16,
    "seventeenth": 17, "eighteenth": 18, "nineteenth": 19,
    "twentieth": 20,
    # Spanish generation ordinals seen in source headlines.
    "undécima": 11, "duodécima": 12, "decimotercera": 13,
    "decimocuarta": 14, "decimoquinta": 15,
}


def _photo_generation_ordinals(text: str) -> list[int]:
    """Generation ordinals in filename/caption/category or entry
    text: "fourteenth generation", "12th generation",
    "generation 13", "decimotercera generación"."""
    low = re.sub(r"[_-]+", " ", (text or "").lower())
    ordinals = [_ORDINAL_WORDS[w] for w in re.findall(
        r"\b(" + "|".join(map(re.escape, _ORDINAL_WORDS)) + r")\s+"
        r"(?:generation|generación|generacion)\b", low)]
    ordinals += [int(n) for n in re.findall(
        r"\b(\d{1,2})(?:st|nd|rd|th)\s+generation\b", low)]
    ordinals += [int(n) for n in re.findall(
        r"\bgeneration\s+(\d{1,2})\b", low)]
    return ordinals


def _photo_generation_ranges(text: str) -> list[tuple[int, int]]:
    """Closed production/model-year ranges in caption/category:
    "(2018–2026)", "model years 2021-2025", "produced 2019 to
    2026". A range that already ended before the release year is
    the predecessor generation, however the photo is labelled."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    ranges = []
    for start, end in re.findall(
            r"\b((?:19|20)\d\d)\s*(?:-|–|—|to|bis)\s*"
            r"((?:19|20)\d\d)\b", text, re.IGNORECASE):
        if int(start) <= int(end):
            ranges.append((int(start), int(end)))
    for start, end in re.findall(
            r"\b((?:19|20)\d\d)\s*(?:-|–|—)\s*(\d\d)\b(?!\d)", text):
        full_end = int(start[:2]) * 100 + int(end)
        if int(start) <= full_end:
            ranges.append((int(start), full_end))
    return ranges


def _photo_introduced_years(text: str) -> list[int]:
    """Generation-introduction years from Commons categories /
    descriptions: "Automobiles introduced in 2018", "production
    began in 2019", "introduced in 2020"."""
    text = re.sub(r"<[^>]+>", " ", text or "").replace("_", " ")
    years = []
    for pat in (r"\bautomobiles introduced in\s+((?:19|20)\d\d)\b",
                r"\bintroduced in\s+((?:19|20)\d\d)\b",
                r"\bproduction (?:began|started|commenced) in\s+"
                r"((?:19|20)\d\d)\b",
                r"\bin production since\s+((?:19|20)\d\d)\b"):
        years += [int(y) for y in re.findall(pat, text,
                                             re.IGNORECASE)]
    return years


def _photo_taken_year(text: str) -> int | None:
    """Year a photo was taken/uploaded, from EXIF/caption/filename
    dates ("2025:04:07", "10th February 2024", "Apr 2026",
    "Autoschau 2025", German filename date "04122026")."""
    text = urllib.parse.unquote(
        re.sub(r"<[^>]+>", " ", text or "")).replace("_", " ")
    months = "|".join(_PHOTO_MONTH_WORDS)
    for pat in (r"\b((?:19|20)\d\d)[:\-](?:0[1-9]|1[0-2])[:\-]"
                r"(?:0[1-9]|[12]\d|3[01])\b",
                r"\b((?:19|20)\d\d)(?:0[1-9]|1[0-2])"
                r"(?:0[1-9]|[12]\d|3[01])\b",
                rf"(?:{months})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+"
                r"((?:19|20)\d\d)",
                rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{months})\.?\s+"
                r"((?:19|20)\d\d)",
                rf"(?:{months})\.?\s+((?:19|20)\d\d)\b",
                r"\b\d{1,2}[.\-/ ]\d{1,2}[.\-/ ]((?:19|20)\d\d)\b",
                r"\b(?:iaa|auto show|motorshow|motor show|nyias|"
                r"mobility show|auto salon|autoschau|auto messe|"
                r"frankfurt|geneva|detroit|tokyo|paris|beijing|"
                r"shanghai|munich|münchen|guangzhou|osaka)"
                r"[^0-9]{0,24}((?:19|20)\d\d)\b",
                r"\b(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])"
                r"((?:19|20)\d\d)\b"):
        match = re.search(pat, text, re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


_CONCEPT_PHOTO_TERMS = ("concept", "prototype", "show car",
                        "showcar", "teaser")
_SHOW_PHOTO_TERMS = ("auto show", "motor show", "motorshow",
                     "mobility show", "auto salon", "autoschau",
                     "auto messe", "iaa", "nyias", "show")


def _photo_release_year(entry: dict) -> int | None:
    """Release year for photo evidence: an explicit model year in
    the entry text wins over a TBA start date (Ford F-150 entry
    starts 2026-12-28 TBA but is the "2027款" Raptor, so a 2025
    show photo is two years stale, not one)."""
    start_year = _release_year(entry)
    brand = entry.get("brand") or ""
    model_token = re.split(r"[^A-Za-z0-9]+",
                           entry.get("model") or "")[0]
    texts = [(entry.get("releaseDate") or {}).get("originalText")
             or "",
             entry.get("model") or "",
             (entry.get("description") or {}).get("en") or "",
             (entry.get("description") or {}).get("original") or ""]
    for text in texts:
        match = re.search(
            r"\b((?:19|20)\d\d)\s*款"
            r"|\bMY\s?((?:19|20)\d\d)\b"
            r"|\b((?:19|20)\d\d)\s+model year\b"
            r"|\bmodel year\s+((?:19|20)\d\d)\b"
            r"|\b((?:19|20)\d\d)\s+model\b", text, re.IGNORECASE)
        if not match and (brand or model_token):
            match = re.match(
                rf"\s*((?:19|20)\d\d)\s+(?:{re.escape(brand)}|"
                rf"{re.escape(model_token)})\b", text, re.IGNORECASE)
            if match:
                year = int(match.group(1))
                if start_year is None or year >= start_year - 1:
                    return year
                continue
        if match:
            year = int(next(g for g in match.groups() if g))
            if start_year is None or year >= start_year - 1:
                return year
    return start_year


def _entry_photo_context(entry: dict) -> dict:
    """Entry-side context for Wikimedia photo evidence checks."""
    model = entry.get("model") or ""
    texts = " ".join([
        model,
        (entry.get("releaseDate") or {}).get("originalText") or "",
        (entry.get("description") or {}).get("en") or ""])
    low = texts.lower()
    return {
        "release_year": _photo_release_year(entry),
        "concept": (entry.get("releaseKind") == "showcar"
                    or "concept" in model.lower()
                    or "prototype" in model.lower()),
        "expect_new_generation": (
            entry.get("variantKind") == "new_model"
            or any(phrase in low for phrase in (
                "next generation", "next-generation", "all-new",
                "all new", "new generation", "nueva generación",
                "neue generation", "全新一代", "新一代"))),
        "generation_ordinals": _photo_generation_ordinals(texts),
    }


def _photo_year_reasons(release_year: int | None, filename: str,
                        caption: str = "", taken: str = "",
                        concept: bool = False,
                        require_evidence: bool = False,
                        categories: str = "", uploaded: str = "",
                        brand: str = "", model: str = "",
                        expect_new_generation: bool = False,
                        generation_ordinals=()) -> list[str]:
    """Why a Wikimedia photo fails the year-evidence checks
    (empty list = acceptable). Strengthened 2026-12-28 after
    three stale-generation photos slipped through on taken/upload
    dates alone: Mazda Spirit Racing 3 (2024 concept photo, no
    year in filename, for a non-concept 2027 entry), Toyota
    Corolla (filename/description without a model year, photo
    dated 2026, old generation for the 2027 car) and Ford F-150
    (2025 show photo, generation name only, for the 2027 Raptor).

    Non-concept entries need positive model-year evidence in
    filename, caption/description or Commons categories, within
    ±1 of the release year; taken/upload dates before
    release-year-minus-1 contradict it. Concept/showcar entries
    need a concept/show mention in filename/caption plus year
    evidence within 4 years. A concept/prototype photo never
    illustrates a non-concept entry. Generation keywords in
    categories/description (closed year ranges, generation
    ordinals, introduction years) contradict a newer release."""
    if release_year is None:
        return []
    reasons = []
    low = re.sub(r"[_-]+", " ", f"{filename} {caption}".lower())
    model_years = (_photo_model_years(filename, brand, model)
                   or _photo_model_years(caption, brand, model)
                   or _photo_model_years(categories, brand, model))
    taken_year = (_photo_taken_year(taken)
                  or _photo_taken_year(filename)
                  or _photo_taken_year(caption))
    upload_year = _photo_taken_year(uploaded)
    concept_mention = any(
        re.search(rf"\b{re.escape(term)}\b", low)
        for term in _CONCEPT_PHOTO_TERMS)
    show_mention = any(
        re.search(rf"\b{re.escape(term)}\b", low)
        for term in _SHOW_PHOTO_TERMS)
    # Generation evidence from categories/description/filename.
    generation_text = f"{filename} {caption} {categories}"
    for range_start, range_end in _photo_generation_ranges(
            generation_text):
        if range_end < release_year:
            reasons.append(
                f"generation-ended:{range_start}-{range_end}"
                f"<{release_year}")
    photo_ordinals = _photo_generation_ordinals(generation_text)
    if generation_ordinals and photo_ordinals and not (
            set(generation_ordinals) & set(photo_ordinals)):
        reasons.append(
            f"generation-ordinal-mismatch:{photo_ordinals}"
            f"!={list(generation_ordinals)}")
    introduced = _photo_introduced_years(f"{caption} {categories}")
    if expect_new_generation and introduced and \
            max(introduced) <= release_year - 7:
        reasons.append(
            f"generation-introduced-too-old:{max(introduced)}"
            f" for new-generation {release_year}")
    if concept:
        if not (concept_mention or show_mention):
            reasons.append("concept-mention-missing")
        dated = [y for y in model_years + [taken_year, upload_year]
                 if y]
        evidence = sorted({y for y in dated
                           + _photo_years(filename)
                           + _photo_years(caption)
                           + _photo_years(categories)
                           if y <= release_year + 1})
        if not evidence:
            reasons.append("concept-year-evidence-missing")
        elif not any(release_year - 4 <= y for y in evidence):
            reasons.append(
                f"concept-photo-too-old:{max(evidence)}"
                f"<{release_year - 4}")
        elif dated and min(dated) < release_year - 4:
            reasons.append(
                f"concept-photo-too-old:{min(dated)}"
                f"<{release_year - 4}")
        return reasons
    if concept_mention:
        reasons.append("concept-photo-for-non-concept-entry")
        return reasons
    if model_years:
        if not any(abs(y - release_year) <= 1 for y in model_years):
            reasons.append(
                f"model-year-mismatch:{sorted(set(model_years))}"
                f"!={release_year}±1")
    elif require_evidence:
        reasons.append("no-model-year-evidence")
    if taken_year is not None and taken_year < release_year - 1:
        reasons.append(
            f"taken-before-release:{taken_year}<{release_year - 1}")
    if upload_year is not None and upload_year < release_year - 1:
        reasons.append(
            f"upload-before-release:{upload_year}"
            f"<{release_year - 1}")
    return reasons


def _photo_year_ok(release_year: int | None, filename: str,
                   caption: str = "", taken: str = "",
                   concept: bool = False,
                   require_evidence: bool = False,
                   categories: str = "", uploaded: str = "",
                   brand: str = "", model: str = "",
                   expect_new_generation: bool = False,
                   generation_ordinals=()) -> bool:
    """Wikimedia photo vs release year (see _photo_year_reasons)."""
    return not _photo_year_reasons(
        release_year, filename, caption, taken, concept=concept,
        require_evidence=require_evidence, categories=categories,
        uploaded=uploaded, brand=brand, model=model,
        expect_new_generation=expect_new_generation,
        generation_ordinals=generation_ordinals)


def _facelift_min_year(entry: dict) -> int | None:
    """Earliest acceptable Commons-photo year for a facelift entry.

    A facelift/derivative release must not be illustrated with the
    pre-facelift car (Timo 2026-12-28: Omoda 5 facelift 2027 showed
    a 2024 Commons photo). Photos dated before release-year-minus-1
    are the old generation unless the filename itself says facelift/
    new. Returns None for non-facelift entries."""
    is_facelift = (entry.get("derivativeType") == "facelift"
                   or "facelift" in (entry.get("model") or "").lower()
                   or entry.get("variantKind") == "derivative")
    if not is_facelift:
        return None
    start = (entry.get("releaseDate") or {}).get("start") or ""
    match = re.match(r"(\d{4})", start)
    return int(match.group(1)) - 1 if match else None


def _wikimedia_photo_url(entry: dict,
                         url: str | None = None) -> str | None:
    """The entry's actual Wikimedia image URL, if the displayed
    photo is Wikimedia-sourced (a Wikimedia credit URL alone does
    not make an OEM-hosted original a Wikimedia photo)."""
    for candidate in (url, entry.get("imageOriginalUrl"),
                      entry.get("imageUrl")):
        if candidate and ("wikimedia" in candidate
                          or "wikipedia" in candidate):
            return candidate
    return None


def _photo_wrong_generation(entry: dict,
                            url: str | None = None) -> bool:
    """Existing Commons/Wikipedia photo fails the year-evidence
    checks (all entries, Timo 2026-12-28; facelift entries keep
    the stricter pre-facelift rejection). Filename-only here —
    caption/category evidence is re-checked by the resolver when
    it re-resolves the entry. The existing photo is only ever
    replaced by a better find, never nulled out (2026-12-31)."""
    chosen = _wikimedia_photo_url(entry, url)
    if not chosen:
        return False
    name = urllib.parse.unquote(urllib.parse.urlparse(chosen).path)
    ctx = _entry_photo_context(entry)
    if _photo_year_reasons(
            ctx["release_year"], name, concept=ctx["concept"],
            require_evidence=True, brand=entry.get("brand") or "",
            model=entry.get("model") or "",
            expect_new_generation=ctx["expect_new_generation"],
            generation_ordinals=ctx["generation_ordinals"]):
        return True  # explicit old year wins over a "facelift" filename
    min_year = _facelift_min_year(entry)
    if min_year is None:
        return False
    years = _photo_years(name.lower())
    return bool(years and max(years) < min_year
                and not any(t in name.lower()
                            for t in _FACELIFT_PHOTO_TERMS))


# --- Placeholder-photo labelling (Timo, 2026-12-31) ------------------------
# When we KNOW the kept photo shows the previous generation (or the
# concept car) and no better photo exists yet, the photo stays (it
# beats the logo for recognition) but is labelled as a placeholder
# in the app instead of silently pretending to be the new car:
#   photoIsPlaceholder: true, photoNote: "previous_generation"|"concept"
# The frontend renders the localised caption; the fields are absent
# for a correct photo. Only positive evidence counts as "known
# wrong" — a Wikimedia photo merely lacking model-year evidence in
# its filename (Cupra Raval, Leapmotor Lafa 5, Tesla Cybercab all
# pass once Commons caption/category metadata is checked) is NOT a
# placeholder. Placeholder entries stay in the resolver todo list,
# so every crawl retries for a proper photo; a successful
# replacement clears the label.
_PLACEHOLDER_PREVIOUS_REASONS = (
    "generation-ended", "generation-ordinal-mismatch",
    "generation-introduced-too-old", "model-year-mismatch",
    "pre-facelift-photo")


def _photo_placeholder_note(entry: dict,
                            url: str | None = None) -> str | None:
    """Placeholder note code for the entry's current photo, or None
    when there is no positive evidence it shows the wrong car."""
    chosen = url or entry.get("imageOriginalUrl")         or entry.get("imageUrl")
    if not chosen or not (entry.get("imageUrl")
                          or entry.get("imageOriginalUrl")):
        return None
    name = urllib.parse.unquote(urllib.parse.urlparse(chosen).path)
    ctx = _entry_photo_context(entry)
    if _wikimedia_photo_url(entry, chosen):
        reasons = _photo_year_reasons(
            ctx["release_year"], name, concept=ctx["concept"],
            require_evidence=True, brand=entry.get("brand") or "",
            model=entry.get("model") or "",
            expect_new_generation=ctx["expect_new_generation"],
            generation_ordinals=ctx["generation_ordinals"])
        if "concept-photo-for-non-concept-entry" in reasons:
            return "concept"
        if any(r.startswith(_PLACEHOLDER_PREVIOUS_REASONS)
               for r in reasons):
            return "previous_generation"
    low = re.sub(r"[_-]+", " ", name.lower())
    if not ctx["concept"] and any(
            re.search(rf"\b{re.escape(term)}\b", low)
            for term in ("concept", "prototype", "show car",
                         "showcar")):  # not "teaser": a teaser shot
        return "concept"  # e.g. official Corolla Concept press shot
    # Facelift/refresh entry illustrated by a photo dated before the
    # facelift window (any host): the pre-facelift car, e.g. the
    # refreshed 2027 Zeekr 001 with a 2025_08 model-page photo.
    # Widths like 1920 are not years here.
    min_year = _facelift_min_year(entry)
    if min_year is not None:
        years = [y for y in _photo_years(name.lower()) if y >= 1990]
        if years and max(years) < min_year and not any(
                t in name.lower() for t in _FACELIFT_PHOTO_TERMS):
            return "previous_generation"
    return None


def _mark_photo_placeholder(entry: dict, note: str | None) -> bool:
    """Set/clear the placeholder label; True when the entry changed."""
    if note:
        changed = not entry.get("photoIsPlaceholder") \
            or entry.get("photoNote") != note
        entry["photoIsPlaceholder"] = True
        entry["photoNote"] = note
        return changed
    changed = bool(entry.pop("photoIsPlaceholder", None))
    changed = bool(entry.pop("photoNote", None)) or changed
    return changed


def _commons_page_metadata(page: dict, info: dict) -> dict:
    """Caption/description, categories, taken and upload dates
    from a Commons API page+imageinfo pair."""
    meta = info.get("extmetadata") or {}
    caption = " ".join(
        (meta.get(k) or {}).get("value") or "" for k in
        ("ImageDescription", "ObjectName"))
    categories = " | ".join(
        [c.get("title") or "" for c in page.get("categories") or []]
        + [((meta.get("Categories") or {}).get("value") or "")
           .replace("|", " | ")])
    return {
        "caption": caption,
        "categories": categories,
        "taken": (meta.get("DateTimeOriginal") or {}).get("value")
        or "",
        # imageinfo timestamp = upload time of the current version.
        "uploaded": info.get("timestamp")
        or (meta.get("DateTime") or {}).get("value") or "",
    }


def _commons_file_title(entry: dict, image_url: str) -> str:
    """Commons file title for an entry's Wikimedia photo, from the
    credit URL if present, else from the image URL basename."""
    credit = entry.get("imageCreditUrl") or ""
    match = re.search(r"/wiki/File:(.+)$", credit)
    if match:
        return urllib.parse.unquote(match.group(1)).replace("_", " ")
    name = urllib.parse.unquote(
        urllib.parse.urlparse(image_url or "").path.rsplit("/", 1)[-1])
    return re.sub(r"^\d+px-", "", name).replace("_", " ")


def _commons_file_metadata(title: str, fetch_json_fn=None) -> dict:
    """Caption/categories/taken/upload metadata for one Commons
    file (empty dict when the lookup fails)."""
    fetch_json_fn = fetch_json_fn or _fetch_json
    params = {"action": "query", "format": "json",
              "titles": f"File:{title}",
              "prop": "imageinfo|categories",
              "iiprop": "url|size|extmetadata|timestamp",
              "cllimit": "max", "clshow": "!hidden"}
    data = fetch_json_fn("https://commons.wikimedia.org/w/api.php?"
                         + urllib.parse.urlencode(params))
    pages = ((data or {}).get("query") or {}).get("pages") or {}
    for page in pages.values():
        info = (page.get("imageinfo") or [None])[0]
        if info:
            return _commons_page_metadata(page, info)
    return {}


def audit_wikimedia_photos(releases: list[dict],
                           fetch_json_fn=None) -> list[dict]:
    """Remaining Wikimedia photos failing the year-evidence
    checks, as [{id, brand, model, releaseYear, image, reasons}].

    Without fetch_json_fn this is an offline, filename-only audit
    (caption/category evidence is not stored in releases.json, so
    a flagged photo may still pass once the resolver re-checks
    its Commons metadata); with fetch_json_fn each file's
    caption, categories, taken and upload dates are fetched from
    Commons first. Entries whose displayed photo is OEM-hosted
    (only the credit points at Commons) are not Wikimedia photos
    and are skipped."""
    failing = []
    for entry in releases:
        chosen = _wikimedia_photo_url(entry)
        if not chosen:
            continue
        filename = urllib.parse.unquote(
            urllib.parse.urlparse(chosen).path)
        metadata = {}
        if fetch_json_fn is not None:
            metadata = _commons_file_metadata(
                _commons_file_title(entry, chosen), fetch_json_fn)
        ctx = _entry_photo_context(entry)
        reasons = _photo_year_reasons(
            ctx["release_year"], filename,
            caption=metadata.get("caption", ""),
            taken=metadata.get("taken", ""),
            concept=ctx["concept"], require_evidence=True,
            categories=metadata.get("categories", ""),
            uploaded=metadata.get("uploaded", ""),
            brand=entry.get("brand") or "",
            model=entry.get("model") or "",
            expect_new_generation=ctx["expect_new_generation"],
            generation_ordinals=ctx["generation_ordinals"])
        min_year = _facelift_min_year(entry)
        if min_year is not None:
            years = _photo_years(filename.lower())
            if years and max(years) < min_year and not any(
                    t in filename.lower()
                    for t in _FACELIFT_PHOTO_TERMS):
                reasons.append(
                    f"pre-facelift-photo:{max(years)}<{min_year}")
        if reasons:
            failing.append({
                "id": entry.get("id"),
                "brand": entry.get("brand"),
                "model": entry.get("model"),
                "releaseYear": ctx["release_year"],
                "image": chosen,
                "reasons": reasons,
            })
    return failing


def _commons_photo(brand: str, model: str, fetch_json_fn=None,
                   min_year: int | None = None,
                   release_year: int | None = None,
                   concept: bool = False,
                   expect_new_generation: bool = False,
                   generation_ordinals=()):
    """Best CC/PD Commons photo whose filename names brand AND model.
    Returns (image_url, credit_url, source_label) or None. With
    min_year (facelift entries), photos dated before it are rejected
    unless the filename indicates facelift/new."""
    fetch_json_fn = fetch_json_fn or _fetch_json
    # Model core: drop trim/prototype suffixes that kill intitle hits.
    core = re.sub(r"\b(?:prototype|concept|facelift|next generation)\b",
                  "", model, flags=re.IGNORECASE).strip(" ()")
    if not core or core.lower() in ("announced model", "unknown model"):
        return None
    pages = {}
    # Brand+model first; distinctive coded models (Q05, GX) also try
    # model-only intitle ("2026 Nevo Q05" carries no Changan token) —
    # the brand/sub-brand filename filter below still applies.
    queries = [f'intitle:"{brand} {core}" filetype:bitmap']
    if any(ch.isdigit() for ch in core):
        queries.append(f'intitle:"{core}" filetype:bitmap')
    for query in queries:
        params = {"action": "query", "format": "json",
                  "generator": "search", "gsrsearch": query,
                  "gsrnamespace": 6, "gsrlimit": 20,
                  # Categories + upload timestamp feed the
                  # year-evidence checks (generation keywords,
                  # upload-vs-release mismatch).
                  "prop": "imageinfo|categories",
                  "iiprop": "url|size|extmetadata|timestamp",
                  "iiurlwidth": 1200,
                  "cllimit": "max", "clshow": "!hidden"}
        data = fetch_json_fn("https://commons.wikimedia.org/w/api.php?"
                             + urllib.parse.urlencode(params))
        pages.update(((data or {}).get("query") or {}).get("pages")
                     or {})
    # Sub-brand filenames count for the parent ("2026 Nevo Q05" is a
    # Changan; "AITO M7" files carry no Seres/Huawei token).
    _sub = {"changan": ("nevo", "deepal"), "byd": ("denza", "yangwang",
            "fangchengbao"), "gac": ("aion", "hyptec", "trumpchi"),
            "gac trumpchi": ("trumpchi", "gac"), "gac group": ("gac",),
            "saic": ("mg", "roewe", "maxus"), "geely": ("zeekr", "lynk"),
            "chery": ("jaecoo", "omoda", "exeed", "jetour"),
            "great wall": ("haval", "tank", "ora", "wey"),
            "dongfeng": ("voyah", "mhero"), "baic": ("arcfox",),
            "faw": ("hongqi", "bestune"), "seres": ("aito",),
            "huawei": ("aito", "luxeed", "stelato", "maextro",
                       "shangjie"), "volkswagen": ("vw",),
            "mercedes-benz": ("mercedes", "amg"),
            "bmw alpina": ("alpina",)}
    brand_tokens = [t for t in re.split(r"[^a-z0-9]+", brand.lower())
                    if len(t) > 2] + list(_sub.get(brand.lower(), ()))
    model_tokens = [t for t in re.split(r"[^a-z0-9]+", core.lower())
                     if t]
    best = None
    for page in pages.values():
        title = page.get("title") or ""
        name = title.lower()
        if not name.endswith((".jpg", ".jpeg", ".png")):
            continue
        if brand_tokens and not any(t in name for t in brand_tokens):
            continue
        if not all(t in name for t in model_tokens):
            continue
        if _photo_motif_suspect(title):
            continue
        info = (page.get("imageinfo") or [{}])[0]
        license_name = ((info.get("extmetadata") or {})
                        .get("LicenseShortName") or {}).get("value") or ""
        if not re.match(r"(CC0|CC BY|Public domain|PD)", license_name):
            continue
        width, height = info.get("width") or 0, info.get("height") or 0
        if width < 800 or (height and width < height):
            continue  # small or portrait: not a card motif
        score = min(width, 4000) / 100.0
        if any(term in name for term in ("cross", "wagon", "touring",
                "convertible", "cabrio", "pickup")) and not any(
                term in core.lower() for term in ("cross", "wagon",
                "touring", "convertible", "cabrio", "pickup")):
            continue  # sibling body style (Corolla Cross != Corolla)
        years = _photo_years(title + " " + (info.get("thumburl") or ""))
        if years and max(years) < 2023:
            continue  # previous generation / classic namesake (Gamma 1980)
        if min_year is not None and years and max(years) < min_year \
                and not any(t in name for t in _FACELIFT_PHOTO_TERMS):
            continue  # pre-facelift car (Omoda 5 2024 for 2027 facelift)
        metadata = _commons_page_metadata(page, info)
        if not _photo_year_ok(
                release_year, title, metadata["caption"],
                metadata["taken"], concept=concept,
                require_evidence=release_year is not None,
                categories=metadata["categories"],
                uploaded=metadata["uploaded"],
                brand=brand, model=core,
                expect_new_generation=expect_new_generation,
                generation_ordinals=generation_ordinals):
            continue  # predecessor / no year evidence (2026-12-28)
        if years:
            score += max(0, max(years) - 2020) * 8  # current gen wins
        if any(term in name for term in _PHOTO_GOOD_TERMS):
            score += 15
        if "rear" in name:
            score -= 10
        image = _valid_image_url(info.get("thumburl") or info.get("url"))
        credit = info.get("descriptionurl") or (
            "https://commons.wikimedia.org/wiki/"
            + urllib.parse.quote(title.replace(" ", "_")))
        if image and (best is None or score > best[0]):
            best = (score, image, credit,
                    f"Wikimedia Commons ({license_name})")
    return best[1:] if best else None


def _wikipedia_photo(brand: str, model: str, fetch_json_fn=None,
                     min_year: int | None = None,
                     release_year: int | None = None,
                     concept: bool = False,
                     expect_new_generation: bool = False,
                     generation_ordinals=()):
    """Infobox image of the en.wikipedia "Brand Model" article.
    The file itself lives on Commons (free licence); credit =
    article. The file's Commons caption/categories/taken/upload
    metadata is fetched for the same year-evidence checks as a
    direct Commons candidate — an infobox filename without a
    year is not evidence by itself."""
    fetch_json_fn = fetch_json_fn or _fetch_json
    core = re.sub(r"\b(?:prototype|concept|facelift)\b", "", model,
                  flags=re.IGNORECASE).strip(" ()")
    if not core:
        return None
    params = {"action": "query", "format": "json", "redirects": 1,
              "titles": f"{brand} {core}", "prop": "pageimages",
              "piprop": "original|thumbnail", "pithumbsize": 1200}
    data = fetch_json_fn("https://en.wikipedia.org/w/api.php?"
                         + urllib.parse.urlencode(params))
    pages = ((data or {}).get("query") or {}).get("pages") or {}
    for page in pages.values():
        if page.get("missing") is not None:
            continue
        # Article title must really be about this brand+model.
        title = (page.get("title") or "").lower()
        if not title.startswith(f"{brand.lower()} {core.lower()}"):
            continue
        image = _valid_image_url(
            (page.get("thumbnail") or {}).get("source")
            or (page.get("original") or {}).get("source"))
        years = _photo_years(image or "")
        if min_year is not None and years and max(years) < min_year \
                and not any(t in (image or "").lower()
                            for t in _FACELIFT_PHOTO_TERMS):
            continue  # infobox still shows the pre-facelift car
        if image:
            filename = urllib.parse.unquote(
                urllib.parse.urlparse(image).path)
            metadata = _commons_file_metadata(
                _commons_file_title({}, image), fetch_json_fn)
            if not _photo_year_ok(
                    release_year, filename,
                    metadata.get("caption", ""),
                    metadata.get("taken", ""), concept=concept,
                    require_evidence=release_year is not None,
                    categories=metadata.get("categories", ""),
                    uploaded=metadata.get("uploaded", ""),
                    brand=brand, model=core,
                    expect_new_generation=expect_new_generation,
                    generation_ordinals=generation_ordinals):
                continue  # infobox shows predecessor / no evidence
        if image and not _photo_motif_suspect(image):
            return (image,
                    "https://en.wikipedia.org/wiki/"
                    + urllib.parse.quote(
                        (page.get("title") or "").replace(" ", "_")),
                    "Wikimedia Commons via Wikipedia")
    return None


def _official_embedded_image(entry: dict, sources: list[dict],
                             fetch_html_fn=None):
    """OEM-hosted image embedded in the entry's source article page.
    Only files on a registered official domain of the entry's brand
    are accepted — the news outlet's own photography is never taken."""
    brand_sources = [s for s in sources
                     if s.get("type") in ("oem", "social")
                     and normalize_brand_name(s.get("brand") or "")
                     == normalize_brand_name(entry.get("brand") or "")]
    if not brand_sources:
        return None
    urls = [s.get("url") for s in entry.get("sources") or []] + \
        [(entry.get("source") or {}).get("url")]
    for url in urls:
        if not url:
            continue
        if fetch_html_fn is not None:
            body = fetch_html_fn(url)
        else:
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml"})
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if "html" not in (resp.headers.get(
                            "Content-Type") or "html"):
                        continue
                    body = resp.read(1_500_000).decode(
                        "utf-8", "replace")
                    url = resp.geturl()
            except Exception:
                continue
        if not body:
            continue
        parser = _OgImageParser()
        try:
            parser.feed(body)
            parser.close()
        except Exception:
            continue
        for _score, _order, content in sorted(
                parser.candidates, reverse=True):
            image = _valid_image_url(
                urllib.parse.urljoin(url, content))
            model_tokens = [t for t in re.split(
                r"[^a-z0-9]+", (entry.get("model") or "").lower())
                if len(t) >= 3]
            if image and not _photo_motif_suspect(image) and any(
                    t in image.lower() for t in model_tokens) and any(
                    is_official_url(s, image) for s in brand_sources):
                return image, url, entry.get("brand")
    return None


def resolve_entry_photo(entry: dict, sources: list[dict],
                        fetch_json_fn=None, fetch_html_fn=None):
    """Steps 2-4 of the photo resolver for one entry.
    Returns (image_url, credit_url, source_label) or None."""
    found = _official_embedded_image(entry, sources, fetch_html_fn)
    if found:
        return found
    min_year = _facelift_min_year(entry)
    ctx = _entry_photo_context(entry)
    found = _commons_photo(
        entry.get("brand") or "", entry.get("model") or "",
        fetch_json_fn, min_year=min_year,
        release_year=ctx["release_year"], concept=ctx["concept"],
        expect_new_generation=ctx["expect_new_generation"],
        generation_ordinals=ctx["generation_ordinals"])
    if found:
        return found
    return _wikipedia_photo(
        entry.get("brand") or "", entry.get("model") or "",
        fetch_json_fn, min_year=min_year,
        release_year=ctx["release_year"], concept=ctx["concept"],
        expect_new_generation=ctx["expect_new_generation"],
        generation_ordinals=ctx["generation_ordinals"])


def backfill_press_photos(releases: list[dict], sources: list[dict],
                          og_image_fn=None, adapter_items_fn=None,
                          limit: int = 60, resolver_fn=None) -> int:
    """Retry official press photos for existing photo-less entries.

    Launch-day/archive entries (Timo 2026-12-28) often arrived via a
    JV adapter or news item before any photo was attached, and the
    seen-state means the item is never re-crawled. Once per run, for
    at most `limit` entries: (1) match the entry's source link against
    the enabled JSON press adapters' current list (cover imageField),
    (2) fetch the official press page's og:image when the entry's
    source is a registered OEM/social source on its official domain.
    News photos are never taken. Returns entries updated."""
    og_image_fn = og_image_fn or fetch_og_image
    # Newest releases first: December/archive launch entries are the
    # ones with press material waiting (Timo 2026-12-28).
    # Near/past releases first (press material exists for launched
    # cars), then the rest by release date; entries whose existing
    # photo motif looks wrong (logo/person/fleet filename) are
    # re-resolved and replaced only on a better hit.
    today = datetime.now(timezone.utc).date()
    def _todo_key(e):
        start = (e.get("releaseDate") or {}).get("start") or "9999"
        try:
            days = (datetime.strptime(start, "%Y-%m-%d").date()
                    - today).days
        except ValueError:
            days = 9999
        near = 0 if days <= 45 else 1
        return (near, abs(days) if near else days)
    todo = sorted((e for e in releases if not e.get("isDemo") and (
                   not e.get("imageUrl")
                   or _photo_motif_suspect(e.get("imageOriginalUrl")
                                           or e.get("imageUrl"))
                   or _photo_wrong_generation(
                       e, e.get("imageOriginalUrl")
                       or e.get("imageUrl"))
                   or e.get("photoIsPlaceholder")
                   or _photo_placeholder_note(e))),
                  key=_todo_key)[:limit]
    if not todo:
        return 0
    # (1) adapter cover images by link
    link_image: dict[str, tuple[str, str]] = {}
    for source in sources:
        adapter = source.get("adapter") or {}
        if not source.get("enabled") or adapter.get("kind") != "json" \
                or not adapter.get("imageField"):
            continue
        try:
            if adapter_items_fn is not None:
                items = adapter_items_fn(source)
            else:
                body = adapter.get("body") \
                    if adapter.get("method") == "POST" else None
                payload, _ = fetch(adapter["url"], {},
                                   method=adapter.get("method", "GET"),
                                   body=body, accept="application/json")
                items = parse_adapter_items(payload, adapter) \
                    if payload else []
        except Exception:
            continue
        for item in items:
            if item.get("image"):
                link_image[item["link"]] = (
                    item["image"], source.get("brand") or "")
    by_name = {(s.get("name") or s.get("brand")): s for s in sources}
    updated = 0
    for entry in todo:
        urls = [s.get("url") for s in entry.get("sources") or []] + \
            [(entry.get("source") or {}).get("url")]
        image = credit = brand = None
        for url in urls:
            if url in link_image:
                image, brand = link_image[url]
                credit = url
                break
        if not image:
            # Match the registered OEM/social source by name (primary
            # source first, then the sources list), else by official
            # domain: manual entries cite e.g. "Stellantis North
            # America" while the registry calls it "Stellantis North
            # America Media", which silently skipped the og:image
            # backfill for Pacifica/Charger (Timo 2026-12-28). The
            # domain match is the actual trust check either way —
            # fetch_og_image re-verifies it before requesting.
            names = [(entry.get("source") or {}).get("name")] + \
                [s.get("name") for s in entry.get("sources") or []]
            candidates = [by_name[n] for n in names if n in by_name]
            candidates += [s for s in sources
                           if s.get("type") in ("oem", "social")
                           and s not in candidates
                           and any(url and is_official_url(s, url)
                                   for url in urls)]
            for source in candidates:
                if source.get("type") not in ("oem", "social"):
                    continue
                for url in urls:
                    if url and is_official_url(source, url):
                        image = og_image_fn(source, {"link": url})
                        if image:
                            credit, brand = url, source.get("brand")
                            break
                if image:
                    break
        if image and _photo_motif_suspect(image):
            image = None  # generic/default og image is not a car photo
        if image:
            # Official og image of a different model (GMC homepage
            # Yukon hero for the HUMMER entry): filename words must
            # not name another model while missing this one entirely.
            fname = urllib.parse.unquote(urllib.parse.urlparse(
                image).path).lower()
            tokens = [t for t in re.split(
                r"[^a-z0-9]+", (entry.get("model") or "").lower())
                if len(t) >= 3]
            words = [w for w in re.split(r"[^a-z]+", fname)
                     if len(w) > 3 and w not in (
                         "image", "photo", "hero", "front", "rear",
                         "content", "media", "dam", "english", "index",
                         "images", "sept", "jpg", "jpeg", "png")]
            if tokens and words and not any(t in fname for t in tokens) \
                    and any(w not in (entry.get("brand") or "").lower()
                            for w in words):
                image = None
        if not image:
            # Multi-step resolver: official embedded image, Wikimedia
            # Commons CC search, Wikipedia infobox (see above).
            found = (resolver_fn or resolve_entry_photo)(entry, sources)
            if found:
                image, credit, brand = found
        # Nothing better found: keep the existing photo references,
        # never null them out (night crawl 2026-12-31 reset Cupra
        # Raval / Leapmotor Lafa 5 / Tesla Cybercab / AITO M7 to
        # null although their image files exist in the repo). A
        # wrong-generation/suspect photo stays a re-resolve
        # candidate via the todo filter above until a better one
        # is actually found.
        if image and image == entry.get("imageOriginalUrl"):
            image = None  # same suspect motif re-found: keep, no churn
        if image and image != entry.get("imageUrl"):
            # A pure photo change is not a content update: no
            # Update badge / updatedAt stamp (a photo swap on the
            # Mercedes-AMG GT 53 created a false update date
            # 2026-12-31).
            entry["imageUrl"] = image
            entry["imageSource"] = brand or entry.get("brand")
            entry["imageCreditUrl"] = credit
            entry["imageOriginalUrl"] = None
            # Proper photo found: the placeholder label goes. (If
            # the new find itself is a known placeholder, e.g. an
            # official concept shot, it is labelled as such.)
            _mark_photo_placeholder(
                entry, _photo_placeholder_note(entry, image))
            updated += 1
        elif entry.get("imageUrl") or entry.get("imageOriginalUrl"):
            # No better photo: a kept photo we know shows the
            # previous generation / concept is labelled, never
            # silently passed off as the new car (Timo 2026-12-31).
            # An existing label is kept while the photo is unchanged
            # (its evidence may live in Commons metadata, not the
            # filename); only a replacement clears it.
            note = _photo_placeholder_note(entry)
            if note and _mark_photo_placeholder(entry, note):
                updated += 1
    return updated


# --- Press-photo localisation (resize server-side) ---------------------------
# Remote press images can be huge (BYD Tai 7 hero: 3840px) and hotlink
# reliability varies, so the crawler downloads each official press image
# ONCE, resizes it to max 1200px wide JPEG q80 and stores it in the repo
# at assets/photos/<entry-id>.jpg; imageUrl then points at the local file
# and imageOriginalUrl keeps the remote original for attribution/audit.
# Pillow is the only non-stdlib dependency and strictly optional: without
# it (or on any download/decode failure) the remote URL stays as-is.
# The GitHub Actions workflow installs Pillow and commits assets/photos
# (see docs/crawl.yml.proposed — workflow files are added by Timo, the
# Muse GitHub App cannot write .github/workflows).
PHOTO_MAX_WIDTH = 1200
PHOTO_JPEG_QUALITY = 80
PHOTO_MAX_DOWNLOAD = 20_000_000


def resize_photo_bytes(data: bytes, max_width: int = PHOTO_MAX_WIDTH,
                       quality: int = PHOTO_JPEG_QUALITY) -> bytes | None:
    """Resize image bytes to <=max_width JPEG; None if Pillow is missing
    or the bytes do not decode as an image. Never upscales."""
    try:
        import io
        from PIL import Image, ImageOps
    except Exception:
        return None
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            if img.width > max_width:
                height = round(img.height * max_width / img.width)
                img = img.resize((max_width, height), Image.LANCZOS)
            if img.mode not in ("RGB", "L"):
                background = Image.new("RGB", img.size, (16, 20, 28))
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGBA")
                    background.paste(img, mask=img.split()[-1])
                    img = background
                else:
                    img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, "JPEG", quality=quality, optimize=True,
                     progressive=True)
            return out.getvalue()
    except Exception:
        return None


def _download_image(url: str, timeout: float = 30.0) -> bytes | None:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "image/avif,image/webp,image/jpeg,image/png,*/*;q=0.8",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            # Some press CDNs serve JPEGs as application/octet-stream
            # (BMW presspage: every BMW/Alpina photo stayed a remote
            # hotlink because of this check, Timo 2026-12-28). Accept
            # generic binary types too — resize_photo_bytes decodes
            # the bytes with Pillow before anything is stored, so a
            # non-image payload still never lands in assets/photos/.
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0] \
                .strip().lower()
            if ctype and not (ctype.startswith("image/")
                              or ctype in ("application/octet-stream",
                                           "binary/octet-stream")):
                return None
            data = resp.read(PHOTO_MAX_DOWNLOAD + 1)
    except Exception:
        return None
    return data if 0 < len(data) <= PHOTO_MAX_DOWNLOAD else None


def localize_images(releases: list[dict], photos_dir: Path,
                    download_fn=_download_image,
                    resize_fn=resize_photo_bytes) -> int:
    """Localise remote press images into assets/photos/<id>.jpg.

    Idempotent: entries already pointing at a local file are skipped.
    A remote imageUrl always (re)downloads, so an editorially replaced
    press photo overwrites the old local file instead of adopting it.
    Failures keep
    the remote URL (retried next run). Returns how many entries changed.
    Two entries sharing one remote image each get their own file copy
    (named by entry id, so blocklist/removal stays per-entry)."""
    changed = 0
    for entry in releases:
        url = entry.get("imageUrl") or ""
        if not url.startswith(("http://", "https://")):
            # Root fix 2026-12-28: a local path whose file is not in
            # the repo (manual/editorial entries localised outside
            # Actions, binary push impossible) 404s forever if skipped.
            # Re-download from the remote original; likewise promote
            # an original-only entry to a displayable remote imageUrl
            # immediately (localisation then replaces it).
            original = entry.get("imageOriginalUrl") or ""
            local_file = photos_dir / Path(url).name if url else None
            if original.startswith(("http://", "https://")) and (
                    not url or not (local_file and local_file.exists()
                                    and local_file.stat().st_size > 0)):
                url = original
                entry["imageUrl"] = url
            else:
                continue  # no image, or already local and present
        safe_id = re.sub(r"[^A-Za-z0-9._-]", "-", entry.get("id") or "")
        if not safe_id:
            continue
        target = photos_dir / f"{safe_id}.jpg"
        data = download_fn(url)
        resized = resize_fn(data) if data else None
        if not resized:
            if target.exists() and target.stat().st_size > 0:
                pass  # download failed: adopt existing local file
            else:
                continue  # keep remote URL; retry next run
        else:
            try:
                photos_dir.mkdir(parents=True, exist_ok=True)
                target.write_bytes(resized)
            except OSError:
                continue
        entry["imageOriginalUrl"] = entry.get("imageOriginalUrl") or url
        entry["imageUrl"] = f"assets/photos/{safe_id}.jpg"
        changed += 1
    return changed


# --- OG share image (1200x630 PNG) -------------------------------------------
# WhatsApp/Facebook ignore SVG og:images, and binary files cannot be
# pushed through the Muse GitHub App — but the Actions crawl commits
# assets/photos/, so the crawler renders the share image itself from
# assets/logo.svg (WebP embedded as base64) with Pillow. Idempotent:
# the source hash is stored in a PNG tEXt chunk; regeneration happens
# only when the logo (or OG_IMAGE_VERSION, bump on layout changes)
# changed. Strictly optional like the photo localisation: no Pillow
# or any failure simply skips, the crawl never breaks over this.
OG_IMAGE_VERSION = 1
OG_IMAGE_NAME = "car-radar-og.png"
_OG_FONT_CANDIDATES = (
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
     "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
)


def _og_font(bold: bool, size: int):
    from PIL import ImageFont
    for bold_path, regular_path in _OG_FONT_CANDIDATES:
        path = bold_path if bold else regular_path
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _render_og_image(logo_bytes: bytes) -> bytes | None:
    """Render the 1200x630 share image (dark UI_V2 purple, logo left,
    title/tagline right) from the logo artwork bytes; None on failure."""
    try:
        import io
        from PIL import Image, ImageDraw, ImageFilter
    except Exception:
        return None
    try:
        width, height = 1200, 630
        img = Image.new("RGB", (width, height), (23, 23, 28))
        # Soft purple glow top-right (small radial, scaled up + blurred).
        glow = Image.new("L", (256, 256), 0)
        gd = ImageDraw.Draw(glow)
        for r in range(128, 0, -1):
            gd.ellipse([128 - r, 128 - r, 128 + r, 128 + r],
                       fill=round(110 * (1 - r / 128) ** 2))
        glow = glow.resize((900, 900)).filter(ImageFilter.GaussianBlur(60))
        purple = Image.new("RGB", (width, height), (88, 44, 160))
        mask = Image.new("L", (width, height), 0)
        mask.paste(glow, (width - 620, -470))
        img = Image.composite(purple, img, mask)
        draw = ImageDraw.Draw(img)
        # Logo left, rounded corners like the app icon.
        with Image.open(io.BytesIO(logo_bytes)) as logo:
            logo = logo.convert("RGB").resize((410, 410), Image.LANCZOS)
        corner = Image.new("L", (410, 410), 0)
        ImageDraw.Draw(corner).rounded_rectangle(
            [0, 0, 409, 409], radius=92, fill=255)
        img.paste(logo, (80, 110), corner)
        draw.rounded_rectangle([80, 110, 489, 519], radius=92,
                               outline=(124, 92, 200), width=2)
        # Title, accent bar, tagline, tab line.
        x = 575
        draw.text((x, 140), "Car Radar", font=_og_font(True, 96),
                  fill=(245, 245, 250))
        draw.rounded_rectangle([x + 2, 278, x + 132, 289], radius=5,
                               fill=(139, 92, 246))
        tagline = _og_font(False, 44)
        draw.text((x, 325), "Upcoming car releases", font=tagline,
                  fill=(198, 194, 214))
        draw.text((x, 385), "worldwide", font=tagline,
                  fill=(198, 194, 214))
        draw.text((x, 492), "News  ·  Timeline  ·  Calendar  ·  Charts",
                  font=_og_font(False, 30), fill=(178, 152, 240))
        out = io.BytesIO()
        img.save(out, "PNG", optimize=True)
        return out.getvalue()
    except Exception:
        return None


def ensure_og_image(photos_dir: Path, logo_svg: Path) -> bool:
    """Generate assets/photos/car-radar-og.png from assets/logo.svg if
    missing or the logo/layout changed. Returns True if (re)generated.
    Never raises: Pillow is optional and a share image must not break
    the crawl."""
    try:
        import base64
        import hashlib
        import io
        svg = logo_svg.read_bytes()
        source_hash = hashlib.sha256(
            svg + f"|og-v{OG_IMAGE_VERSION}".encode()).hexdigest()
        target = photos_dir / OG_IMAGE_NAME
        if target.exists() and target.stat().st_size > 0:
            try:
                from PIL import Image
                with Image.open(target) as existing:
                    if (existing.size == (1200, 630)
                            and existing.text.get("car-radar-og-source")
                            == source_hash):
                        return False  # up to date
            except Exception:
                pass  # unreadable/corrupt: regenerate below
        match = re.search(rb"data:image/[a-z]+;base64,([A-Za-z0-9+/=]+)", svg)
        if not match:
            return False
        png = _render_og_image(base64.b64decode(match.group(1)))
        if not png:
            return False
        from PIL import Image
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("car-radar-og-source", source_hash)
        with Image.open(io.BytesIO(png)) as rendered:
            photos_dir.mkdir(parents=True, exist_ok=True)
            rendered.save(target, "PNG", optimize=True, pnginfo=info)
        return True
    except Exception:
        return False


def parse_feed(xml_bytes: bytes) -> list[dict]:
    """Parse RSS 2.0 or Atom into [{title, link, summary, published, image}]."""
    root = ET.fromstring(xml_bytes.lstrip())  # Aston Martin feed has leading space
    items = []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    def local(node, name):
        for child in node:
            if child.tag.rsplit("}", 1)[-1] == name:
                return child.text or ""
        return ""
    def summary_of(node):
        """Longest summary-ish text in the item. YouTube Atom puts the
        video description in media:description (nested in media:group),
        WordPress in content:encoded, some OEM feeds only in content —
        reading just <description>/<summary> left 29% of items with an
        empty summary and no date to find (diagnosis 2026-12-26)."""
        best = ""
        for child in node.iter():
            if child is node:
                continue
            if child.tag.rsplit("}", 1)[-1] in ("description", "summary",
                                                "content", "encoded"):
                text = strip_html("".join(child.itertext()))
                if len(text) > len(best):
                    best = text
        return best[:1500]
    # RSS 2.0 (<item>) and RSS 1.0/RDF (namespaced <item>, e.g. Car Watch JP)
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "item":
            continue
        items.append({
            "title": strip_html(local(node, "title")),
            "link": local(node, "link").strip(),
            "summary": summary_of(node),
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
            "summary": summary_of(node),
            "published": (node.findtext("atom:published", "", ns)
                          or node.findtext("atom:updated", "", ns)).strip(),
            "image": _feed_image(node),
        })
    return [i for i in items if i["title"] and i["link"]]


def fetch(url: str, cache_entry: dict, method: str = "GET",
          body: dict | None = None,
          accept: str = "application/rss+xml, application/atom+xml, "
                        "application/xml, text/xml"
          ) -> tuple[bytes | None, dict]:
    """Conditional GET (or one JSON POST for press adapters whose public
    list endpoint needs a page body). Returns (body or None if 304 /
    unchanged content hash, updated cache entry)."""
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if cache_entry.get("etag"):
        headers["If-None-Match"] = cache_entry["etag"]
    if cache_entry.get("lastModified"):
        headers["If-Modified-Since"] = cache_entry["lastModified"]
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, headers=headers, data=data,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = resp.read()
            entry = {"etag": resp.headers.get("ETag"),
                     "lastModified": resp.headers.get("Last-Modified"),
                     "contentHash": hashlib.sha256(payload).hexdigest()}
            if cache_entry.get("contentHash") == entry["contentHash"]:
                return None, entry  # unchanged page: no parsing, no cost
            return payload, entry
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, cache_entry
        raise


# --- HTML/JSON press adapters (Timo, 2026-12-28) ---------------------------
# OEM/JV press pages without RSS (China JVs, Mercedes/Porsche press):
# a source may carry an "adapter" instead of a feedUrl:
#   {"kind": "html", "url": <list page>, "linkPattern": <regex on href>,
#    "datePattern": <regex searched around the anchor>,
#    "titleStripPattern": <optional regex removed from the title>}
#   {"kind": "json", "url": <public list endpoint the page itself calls>,
#    "method": "GET"|"POST", "body": {...}, "itemsPath": "rows",
#    "titleField": "nTitle", "dateField": "releaseStartTime",
#    "linkTemplate": "https://…/NewsDetails?id={id}",
#    "imageField": "cover.cnameUrl" (optional dotted path, list indexes
#    allowed: "exts.0.pcUpload" — official press cover, Timo 2026-12-28:
#    launch-day JV entries arrived photo-less without it)}
# Headlines/links/dates only — no article bodies, no login, no bot-wall
# bypass; a blocked or JS-only page stays a registry entry with a note.
# robots.txt is fetched once per origin per run (cached in state) and a
# disallowed adapter URL is skipped, recorded as "robots_blocked" in the
# feed health so it surfaces like a chronic empty feed.

def _robots_for(url: str, cache: dict):
    """(allowed, crawl_delay) for url per the origin's robots.txt."""
    from urllib.robotparser import RobotFileParser
    parts = urllib.parse.urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    if origin not in cache:
        parser = RobotFileParser()
        try:
            req = urllib.request.Request(
                origin + "/robots.txt",
                headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                text = resp.read(200_000).decode("utf-8", "ignore")
            parser.parse(text.splitlines())
        except urllib.error.HTTPError as e:
            # 401/403 on robots.txt = stay out; other 4xx (404 etc.)
            # means no restrictions (RFC 9309).
            parser.parse(["User-agent: *",
                          "Disallow: /" if e.code in (401, 403)
                          else "Allow: /"])
        except Exception:
            parser.parse(["User-agent: *", "Allow: /"])
        cache[origin] = parser
    parser = cache[origin]
    delay = parser.crawl_delay("CarWorldRadar") or \
        parser.crawl_delay("*") or 0
    return parser.can_fetch("CarWorldRadar", url), float(delay)


def _adapter_date(raw: str | None, order: str | None = None) -> str | None:
    """Adapter date text -> ISO date string (published), or None.
    Handles ISO, 2026年11月19日, 24/11/2026 (dd/mm; adapter may set
    "dateOrder": "mdy" for US-style 12/17/2026, Bugatti), 'December 15,
    2026', 'Dec. 24, 2026' (Mazda) and '16 DEC 26' (Bentley)."""
    if not raw:
        return None
    raw = raw.strip()
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw) or \
        re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", raw)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", raw)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        # dd/mm unless the adapter declares mdy or dd/mm is impossible
        month, day = (a, b) if order == "mdy" or (b > 12 >= a) else (b, a)
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{m.group(3)}-{month:02d}-{day:02d}"
        return None
    parsed = parse_published(raw)
    if parsed:
        return parsed.isoformat()
    # Abbreviated months: "Dec. 24, 2026", "Sept. 29, 2026", "16 DEC 26"
    cleaned = re.sub(r"\b(Sept|Sep|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Oct|Nov|Dec)"
                     r"\.?(?=\s)", lambda mm: mm.group(1)[:3].title(), raw,
                     flags=re.I)
    for fmt in ("%B %d, %Y", "%d %B %Y", "%b %d, %Y", "%d %b %y",
                "%d %b %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


_ANCHOR_RE = re.compile(
    r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)


def _parse_html_adapter(html_text: str, adapter: dict,
                        base_url: str) -> list[dict]:
    link_re = re.compile(adapter["linkPattern"])
    date_re = re.compile(adapter["datePattern"]) \
        if adapter.get("datePattern") else None
    strip_re = re.compile(adapter["titleStripPattern"]) \
        if adapter.get("titleStripPattern") else None
    items, seen_links = [], set()
    for m in _ANCHOR_RE.finditer(html_text):
        href = html.unescape(m.group(1)).strip()
        if not link_re.search(href):
            continue
        link = urllib.parse.urljoin(base_url, href)
        if link in seen_links:
            continue
        title = re.sub(r"\s+", " ", strip_html(m.group(2))).strip()
        published = None
        if date_re:
            # Date usually sits in the card around the anchor: inside
            # it (Mercedes/BMW APAC), right after it (Beijing Benz
            # news_date span) or just before it (Porsche teaser-date).
            # Take the closest one, not the first in a wide window —
            # a list page's first date belongs to another item.
            dm = date_re.search(title)
            if not dm:
                after = strip_html(html_text[m.end():m.end() + 300])
                dm = date_re.search(after)
            if not dm:
                before = strip_html(
                    html_text[max(0, m.start() - 800):m.start()])
                matches = list(date_re.finditer(before))
                dm = matches[-1] if matches else None
            if dm:
                published = _adapter_date(dm.group(0),
                                          adapter.get("dateOrder"))
        if strip_re:
            title = re.sub(r"\s+", " ",
                           strip_re.sub(" ", title)).strip(" |-·")
        if len(title) < 6:
            continue
        seen_links.add(link)
        items.append({"title": title, "link": link, "summary": "",
                      "published": published or "", "image": None})
    return items[:60]


def _parse_json_adapter(payload: bytes, adapter: dict) -> list[dict]:
    data = json.loads(payload.decode("utf-8", "ignore"))
    node = data
    for key in (adapter.get("itemsPath") or "").split("."):
        if key:
            node = node[key] if isinstance(node, dict) else []
    items = []
    for row in node if isinstance(node, list) else []:
        if not isinstance(row, dict):
            continue
        title = re.sub(r"\s+", " ", strip_html(
            str(row.get(adapter["titleField"]) or ""))).strip()
        try:
            link = adapter["linkTemplate"].format(**row)
        except (KeyError, IndexError):
            continue
        if len(title) < 6 or not link.startswith(("http://", "https://")):
            continue
        image = None
        if adapter.get("imageField"):
            node = row
            for part in adapter["imageField"].split("."):
                if isinstance(node, list) and part.isdigit() \
                        and int(part) < len(node):
                    node = node[int(part)]
                elif isinstance(node, dict):
                    node = node.get(part)
                else:
                    node = None
                    break
            image = _valid_image_url(node if isinstance(node, str)
                                     else None)
            if image and "default" in image:
                image = None  # placeholder cover, not a press photo
        items.append({
            "title": title, "link": link, "summary": "",
            "published": _adapter_date(next(
                (str(row[f]) for f in
                 [adapter.get("dateField")] + adapter.get("dateFields", [])
                 if f and row.get(f)), "")) or "",
            "image": image})
    return items[:60]


def parse_adapter_items(payload: bytes, adapter: dict) -> list[dict]:
    """Press-adapter payload -> feed-shaped items (title/link/date)."""
    if adapter.get("kind") == "json":
        return _parse_json_adapter(payload, adapter)
    return _parse_html_adapter(
        payload.decode("utf-8", "ignore"), adapter, adapter["url"])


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
    "ra mắt", "giới thiệu", "mở bán", "发布", "推出", "trình làng",
    "meluncur", "diluncurkan", "peluncuran", "diperkenalkan",
    "เปิดตัว", "วางจำหน่าย",
    # CS/EL/RO/RU/SV strong release language
    "premiér", "uvedení na trh", "πρεμιέρα", "λανσάρισμα",
    "premieră", "lansare", "премьера", "дебют", "старт продаж",
    "поступит в продажу", "premiär", "världspremiär", "lansering",
    "lanseras", "säljstart", "nouveautés", "novità", "novedades",
    "即将上市", "即将发布", "即将亮相", "开启预售", "官图发布",
    "発売予定", "登場予定", "출시 예정", "공개 예정",
    # AR / FA strong release language (generic تقديم/معرفی/عرضه alone
    # stay in KEYWORDS: "معرفی شد" is the launch announcement shape)
    "إطلاق", "تدشين", "الكشف عن", "كشف النقاب", "الظهور الأول",
    "بدء البيع", "فتح باب الحجز", "الحجز المسبق", "بدء التسليم",
    "رونمایی", "پرده برداری", "معرفی شد", "به بازار آمد",
    "آغاز فروش", "پیش فروش", "آغاز تحویل",
]
# Title words that make a story price/waiting-time news rather than a release.
PRICE_MARKERS = ["now costs", "costs $", "costs €", "price", "prices",
                 "pricing", "wait until", "waiting time", "$", "€",
                 "precio", "precios", "prix", "prezzo", "prezzi",
                 "preço", "preços", "preco", "prijs", "prijzen",
                 "cena", "ceny", "cenę", "cenie", "fiyat", "fiyatı", "fiyatlar",
                 "価格", "가격", "价格", "售价", "giá", "harga", "ราคา",
                 # AR/FA: سعر/أسعار/ريال/درهم, قیمت/تومان
                 "سعر", "أسعار", "ريال", "درهم", "قیمت", "تومان"]


def _contains_any(text: str, terms: list[str]) -> bool:
    """Any term in text? Latin-script terms must start at a word boundary
    (prefix match, so "launch" still hits "launches"), which keeps IT
    "bilancio" (balance sheet) from matching "lancio" and ES "escena"
    from matching PL "cena". CJK/Thai/Hangul/Arabic-script terms match
    as substrings (Arabic prefixes و/ال attach to the word: وإطلاق).
    Arabic script is folded first (ي/ك vs ی/ک, digits, ZWNJ), so one
    term list serves ar and fa feeds."""
    text = normalize_arabic_script(text)
    for term in terms:
        term = normalize_arabic_script(term)
        if term[0].isascii() or ord(term[0]) < 0x250:  # Latin script
            if re.search(r"(?<!\w)" + re.escape(term), text):
                return True
        elif term in text:
            return True
    return False


def _contains_price_marker(text: str) -> bool:
    """Price markers as whole words, so "priceless" is not price news and
    ES "escena" does not trip PL "cena". Symbols/CJK/Arabic match as
    substrings (أسعار contains سعر after folding only via its own term)."""
    text = normalize_arabic_script(text)
    for term in PRICE_MARKERS:
        term = normalize_arabic_script(term)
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
    "formula e", "formel e", "motorsport", "driver line-up",
    "driver lineup",
    "rally", "rallye", "race car", "racecar", "racing car", "rennwagen",
    "voiture de course", "coche de carreras", "auto da corsa",
    "فورمولا", "فرمول یک", "سيارة سباق", "خودروی مسابقه", "رالي", "رالی",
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
    "مزاد", "مزایده",
    "đấu giá", "lelang", "ประมูล",
]
_MOTORCYCLE_TITLE_TERMS = [
    "motorcycle", "motorbike", "scooter", "motorrad", "motorroller",
    "kleinkraftrad", "motocicleta", "motocyclette", "motocicletta",
    "motorfiets", "motocykl", "motosiklet", "オートバイ", "スクーター", "오토바이",
    "스쿠터", "摩托车", "踏板车", "xe máy", "sepeda motor",
    "دراجة نارية", "موتورسیکلت", "اسکوتر",
    "รถจักรยานยนต์", "สกู๊ตเตอร์",
]
# German "Roller" (scooter) as a whole word only, never "rollercoaster".
_MOTORCYCLE_TITLE_CODES = ["roller", "rollers"]
_USED_CAR_TITLE_TERMS = [
    "used car", "used-car", "gebrauchtwagen", "중고차", "中古車", "二手车",
    "coche usado", "coches usados", "voiture d'occasion", "auto usata",
    "carro usado", "tweedehands auto", "samochód używany", "ikinci el",
    "xe cũ", "mobil bekas", "รถมือสอง",
    "سيارات مستعملة", "خودروی دست دوم", "کارکرده",
]
# Tech/developer conferences are events, not vehicles (Hyundai Pleos 27).
_CONFERENCE_STRONG_TERMS = [
    "developer conference", "tech conference", "technology conference",
    "conférence consacrée aux logiciels", "développeurs",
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
    "mở bán", "发布", "推出", "بدء البيع", "آغاز فروش", "پیش فروش",
]


def _contains_code(text: str, codes: list[str]) -> bool:
    """Whole-word match for short codes ("f1" must not hit "F150")."""
    return any(re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", text)
               for c in codes)


_INFRA_TITLE_TERMS = [
    "charging station", "charging stations", "charging network",
    "ladestation", "ladenetz", "闪充站", "闪充高速站", "充电站", "充电网络", "换电站",
    "estación de carga", "station de recharge", "충전소", "充電ステーション",
    "محطة شحن", "ایستگاه شارژ",
]
_SUPPLIER_TECH_TERMS = ["mobis", "technologies at ces", "tecnologias de mobilidade",
                        "mobility technologies", "robotics technologies"]
_LISTICLE_TITLE_TERMS = ["upcoming cars", "cars in india: what to expect",
                         "what to expect?", "best upcoming", "top upcoming",
                         # 2026-12-28 gate failure run: multi-model
                         # roundups that slipped through as one entry.
                         "big launches", "launches confirmed",
                         "周看点", "weekly roundup", "week in review"]
# Software/feature rollouts for existing cars are not releases
# (2026-12-28: BYD God's Eye OTA as "BYD 300", Tesla V2L function).
_SOFTWARE_TITLE_TERMS = [
    "ota推送", "ota update", "over-the-air update", "software update",
    "天神之眼", "城市领航", "자율주행", "sistema v2l", "v2l function",
    "bidirectional charging function", "función v2l", "fsd", "autopilot",
    "driver assistance software", "full self-driving", "supervised",
    "تحديث برمجي", "به روزرسانی نرم افزاری",
]
# Supplier component news (2026-12-28: Tokai Rika illuminated emblem
# for the Lexus TZ became a "Lexus TZ" release).
_SUPPLIER_COMPONENT_TERMS = [
    "东海理化", "発光エンブレム", "illuminated emblem",
    # Topy Industries wheel launch misread as Suzuki model (2026-12-28):
    "新作ホイール", "ドレスアップホイール", "トピー実業", "全新车色",
    "alloy wheels", "new wheels", "tail lamp", "tail lamps", "led tail",
    "aftermarket parts", "cooling chip", "solid-state active cooling",
    "airjet", "mobile canteen", "body-swap", "logistics robotics",
]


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
    # 2026-12-29: a race car named in the title (GWM GT3赛车版) is
    # motorsport even when the summary generically says 发布/推出
    # (a 发布会 press conference, a 发布 architecture reveal); only an
    # explicit sale signal (on sale, 上市, 预售, orders open ...) for a
    # road model escapes. Generic launch words are not a sale.
    explicit_sale = _contains_any(
        f"{title}. {summary}",
        [t for t in _ROAD_SALE_TERMS if t not in ("发布", "推出")]) \
        or "正式发布" in f"{title}. {summary}" \
        or "发布上市" in f"{title}. {summary}"
    # 赛车场 is a racetrack venue (Xiaomi SU7 Ultra announced at 上海
    # 国际赛车场）, not a race car; it must not trigger 赛车.
    motorsport_title = title.replace("赛车场", "")
    if not explicit_sale and (_contains_any(motorsport_title,
                                           _MOTORSPORT_TITLE_TERMS)
                              or _contains_code(title, _MOTORSPORT_TITLE_CODES)
                              # 2026-12-28: rally/F1 cars whose titles hide it
                              # ("Toyota Is Finally Ready...", "AMR
                              # Dreadnought First Look") name WRC/Rally1/F1
                              # in the lead.
                              or _contains_code(summary[:300],
                                                _MOTORSPORT_TITLE_CODES)):
        return "motorsport"
    if _contains_any(title, _AUCTION_TITLE_TERMS) \
            or _contains_any(summary[:300], _AUCTION_TITLE_TERMS):
        # 2026-12-28: classic Camaro "also for sale" — the Mecum auction
        # was only in the summary lead, not the title.
        return "auction"
    if _contains_any(title, _MOTORCYCLE_TITLE_TERMS) \
            or _contains_code(title, _MOTORCYCLE_TITLE_CODES) \
            or _contains_any(summary[:250], _MOTORCYCLE_TITLE_TERMS):
        return "motorcycle"  # scooter often only named in summary lead
    if _contains_any(title, _USED_CAR_TITLE_TERMS):
        return "used-car"
    # Infrastructure openings (BYD 3000th flash-charging station),
    # supplier CES tech showcases (Hyundai Mobis) and upcoming-cars
    # listicles (Jeep India roundup) are not model releases (2026-12-27).
    if _contains_any(title, _INFRA_TITLE_TERMS) \
            or _contains_any(summary[:200], _INFRA_TITLE_TERMS):
        return "infrastructure"
    if _contains_any(title, _SUPPLIER_TECH_TERMS):
        return "supplier-tech"
    if _contains_any(title, _SOFTWARE_TITLE_TERMS):
        return "software-update"
    if _contains_any(title, _SUPPLIER_COMPONENT_TERMS):
        return "supplier-component"
    # 2026-12-28 post-crawl junk (Timo): battery-swap/network news,
    # summits/events, lifestyle collaborations, digitalisation and
    # factory-tour press, local-production considerations, company
    # roll-out news without a model, ADAS-software rivals, book prizes,
    # production-end stories and "Motoring Newsmaker No N" listicles.
    if _contains_any(title, (
            "swap network", "explores joining", "summit",
            "capsule collection", "collaboration car", "factory tour",
            "visitor experience", "digital commissioning",
            "commissioning ecosystem", "local production",
            "product roll-out", "product rollout", "book prize",
            "fsd rival", "motoring newsmaker", "newsmaker no",
            "unplugging", "hosts bevision", "bevisioneers",
            "considering local", "considers local",
            # 2026-12-28 late crawl: AI/language models, engineer tips,
            # deals, expansion and product-offensive listicles are
            # company news, not model announcements (Timo).
            "language model", "voice model", "speech model", "ai model",
            "语音模型", "语言模型", "大模型", "omnivoice",
            "engineer reveals", "engineer shares", "simple trick",
            "sign deal", "signs deal", "signed a deal", "deal to develop",
            "asia-pacific expansion", "asia pacific expansion",
            "accelerates expansion", "expansion in", "market expansion",
            "product offensive", "produktoffensive", "model offensive",
            "new luxury suvs to wait", "suvs to wait for",
            "physical ai", "humanoid robot launch", "robot launch",
            # 2026-12-29: prediction scorecards (Musk/Tesla 命中率 25%)
            # are company news, not a vehicle announcement.
            "命中率", "预测兑现", "prediction scorecard",
            # 2026-12-30 night crawl: XPeng CEO interview on the
            # humanoid-robot business became "XPeng 何小鹏" (CEO name
            # as model); a Result Japan custom model evoking the RX-7
            # became a "Mazda RX-7" release; a "4 New ... Cars To Wait
            # For" listicle became "Maruti Suzuki Hybrid".
            "人形机器人", "humanoid robot",
            "cars to wait for")) \
            or "カスタムモデル" in summary[:300]:
        return "company-news"
    if re.search(r"\b\d+\+\s+new\b.*\b(?:suvs|cars|models)\b", title):
        return "company-news"  # "10+ New Luxury SUVs..." offensive/listicle
    if _contains_any(summary[:300], (
            "production of the", "production will officially come to an end",
            "come to an end after")) and _contains_any(
            title, ("ending", "unplugging", "end of")):
        return "production-end"
    # "New 7 Seater Launches 2027 – Mahindra, Tata, ..." listicle shape:
    # a launches-<year> title naming several brands is a roundup.
    if re.search(r"launches?\s+20\d\d\s*[\u2013\-]", title):
        return "listicle"
    # Show premiere roundups naming a brand+model are release news, not
    # listicle junk ("Auto Shanghai 2027: BYD Seal 08 world premiere");
    # generic upcoming-cars lists without a model stay rejected.
    if _contains_any(title, _LISTICLE_TITLE_TERMS) \
            and not _model_candidates(item["title"]) \
            and not show_premiere(item["title"]):
        return "listicle"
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
    # A premiere at a known auto show (CES included) is a vehicle
    # release, not a tech-conference item.
    if not vehicle_signal and show_premiere(
            f"{item['title']}. {item.get('summary', '')}"):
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
    title = normalize_arabic_script(item["title"].lower())
    summary = normalize_arabic_script(item.get("summary", "").lower())
    # Corporate/lifestyle press noise (appointments, golf, Christmas, art):
    # OEM press feeds mix these in; they are never vehicle releases.
    if any(normalize_arabic_script(w) in title for w in (
            "appointment", "appoints", "leadership", "regional director",
            "christmas", "golf tournament", "golf club", "handmade", "paper cutting", "art exhibition",
            "sponsorship", "partnership with", "financial results",
            "strategic plan", "product renewal", "global growth",
            "sales figures", "deliveries in", "record sales",
            # 2026-12-26 funnel: sales/finance/legal/personnel stories
            # with a future date are not releases.
            "price hike", "prices to rise", "to get costlier", "price increase",
            "financing plan", "financing plans", "bond issue", "green abn",
            "legal battle", "lawsuit", "court ruling", "design boss",
            "crash test", "production to end", "production ends",
            "end of production", "charging station", "charging stations",
            "flash chargers", "strategic cooperation", "战略合作",
            "销量", "交付数据", "融资租赁", "债券", "涨价", "价格上调",
            "판매 실적", "판매량", "생산 종료", "生産終了",
            "software update", "over-the-air update", "humanoid robot",
            "robotaxi collaboration", "휴먼 로봇", "로보택시 협업",
            "to exhibit at", "exhibit at tokyo", "出展概要", "出展する",
            "custom car proposal", "カスタム車を提案",
            "top 10 car launches", "top 10 launches",
            "car of the year", "올해의 차", "수상", "销量榜", "销量第一",
            "交付数据", "交付量", "交付破万", "announces pricing",
            "available to order now", "safety test", "安全公开实测",
            "cable theft", "ダンパー", "安全标准", "闪充站", "换电站",
            "financiamento", "carro de corrida", "concours d'elegance",
            "concours d’élégance", "festival of speed", "sells two plants",
            "underrated", "過小評価", "乗車定員", "in practice",
            "behind the scenes", "how ford took over", "drifting",
            # 2026-12-28 crawl: personnel (Honda new president), software
            # feature (Silverado AI assistant), battery tech without a
            # model (Toyota solid-state), show attendance without a named
            # model (Maserati at Brussels), year-in-review (Skoda journey),
            # general-tech digest/hotel stories from zh tech portals
            # (IT之家早报 phone item as "BYD K90", Lamborghini hotel).
            "new president", "announces president", "ai assistant",
            "solid-state batteries", "solid state batteries",
            "solid-state ev batteries", "solid-state battery",
            "takes center stage", "takes centre stage",
            "journey through", "早报", "酒店",
            "로봇", "ロボット", "个月卖", "同场验证", "安全验证",
            "验证 “安全", "corridas gt", "carro oficial da",
            # AR/FA feed noise (2026-12-28 Saudi/Iran probe): recalls,
            # fines, accidents/repairs, sales stats, price lists, sales
            # schemes/lotteries, import policy, plates, petrol prices.
            "استدعاء", "تستدعي", "غرامة", "تغرم", "حادث", "إصلاح",
            "صيانة", "مبيعات", "أسعار السيارات", "قیمت خودرو",
            "قیمت بنزین", "شرایط فروش", "ثبت نام", "قرعه کشی",
            "واردات خودرو", "پلاک", "تخفیف", "فروش فوری",
            "أخبار السيارات في أسبوع", "بدائل", "تحویل پارت",
            "يدشن مرحلة", "فروش اقساطی", "فروش نقدی")):
        return False
    title_strong = _contains_any(title, STRONG_KEYWORDS)
    if _contains_price_marker(title) and not title_strong:
        return False
    if title_strong or _contains_any(title, KEYWORDS):
        return True
    # Show premiere named in the title is release language even when the
    # phrasing misses the keyword lists ("BYD Seal 08 at 上海车展首发"
    # already hits 首发; "Concept X for Auto Shanghai" does not).
    if show_premiere(item["title"]) and _model_candidates(item["title"]):
        return True
    if _contains_any(summary, STRONG_KEYWORDS) \
            and (normalize_date(item.get("summary", ""))
                 or show_premiere(item.get("summary", ""))):
        return True
    return False


# Extra title aliases -> canonical brand as shown in the app. Registry brand
# names like "SAIC / MG" are split on " / " automatically in detect_brand().
BRAND_ALIASES = {
    "vw": "Volkswagen", "mercedes": "Mercedes-Benz", "citroen": "Citroën",
    "xpeng": "XPeng", "nio": "NIO", "skoda": "Skoda", "cupra": "Cupra",
    "xiaomi": "Xiaomi", "xiaomi auto": "Xiaomi", "denza": "Denza",
    "ora": "ORA", "chevy": "Chevrolet", "range rover": "Land Rover",
    "alpina": "BMW Alpina", "freelander": "Freelander", "aiva": "AIVA", "emta": "EMTA", "emt": "EMTA", "gwm": "Great Wall",
    "great wall motors": "Great Wall", "saic motor": "SAIC", "mg motor": "MG",
    "lynk&co": "Lynk & Co", "lynk and co": "Lynk & Co",
    "chang'an": "Changan", "gac aion": "Aion", "gac hyptec": "Hyptec",
    # GAC Group is the parent; Trumpchi/Aion/Hyptec are its sub-brands
    # (Timo 2026-12-30, GN8 PHEV is a GAC Trumpchi, not generic GAC).
    "trumpchi": "GAC Trumpchi", "gac trumpchi": "GAC Trumpchi",
    "gac": "GAC Group", "gac group": "GAC Group",
    # Seres Group owns Seres/AITO/AIVA; HIMA is only the Huawei alliance
    # (Timo 2026-12-30), never the entry brand/group itself.
    "seres group": "Seres Group", "aito": "AITO",
    # BYD/NIO sub-brands in spaced spelling (CnEVPost: "Fang Cheng Bao")
    "fang cheng bao": "Fangchengbao", "fangchengbao": "Fangchengbao",
    "yangwang": "Yangwang", "firefly": "Firefly", "onvo": "Onvo", "luxeed": "Luxeed",
    "stelato": "Stelato", "maextro": "Maextro", "shangjie": "Shangjie",
    # Chinese native names (zh feeds: 比亚迪/奇瑞/特斯拉 never matched
    # the Latin registry names — 0/120 brand detections on 2026-12-26)
    "比亚迪": "BYD", "奇瑞": "Chery", "吉利": "Geely", "长安": "Changan",
    "长城": "Great Wall", "哈弗": "Haval", "坦克": "Tank", "蔚来": "NIO",
    "小鹏": "XPeng", "理想": "Li Auto", "小米": "Xiaomi",
    "特斯拉": "Tesla", "大众": "Volkswagen", "宝马": "BMW", "奔驰": "Mercedes-Benz",
    "奥迪": "Audi", "英仕派": "Honda", "gl8": "Buick", "保时捷": "Porsche", "丰田": "Toyota", "本田": "Honda",
    "日产": "Nissan", "现代": "Hyundai", "起亚": "Kia", "极氪": "Zeekr",
    "领克": "Lynk & Co", "红旗": "Hongqi", "东风": "Dongfeng", "岚图": "Voyah",
    "腾势": "Denza", "方程豹": "Fangchengbao", "仰望": "Yangwang",
    "问界": "AITO", "智界": "Luxeed", "享界": "Stelato", "尊界": "Maextro",
    "尚界": "Shangjie",  # 鸿蒙智行 (HIMA) is the alliance, not a brand
    "零跑": "Leapmotor", "哪吒": "Neta", "阿维塔": "Avatr", "深蓝": "Deepal",
    "启源": "Changan Nevo", "星途": "Exeed", "捷途": "Jetour",
    "广汽传祺": "GAC Trumpchi", "传祺": "GAC Trumpchi",
    "广汽集团": "GAC Group", "广汽": "GAC Group",
    "埃安": "Aion", "昊铂": "Hyptec", "上汽": "SAIC", "名爵": "MG", "荣威": "Roewe",
    "五菱": "Wuling", "宝骏": "Baojun", "智己": "IM Motors", "大通": "Maxus",
    "北汽": "BAIC", "极狐": "Arcfox", "一汽": "FAW", "奔腾": "Bestune",
    "江淮": "JAC", "赛力斯": "Seres", "乐道": "Onvo", "萤火虫": "Firefly",
    "路特斯": "Lotus", "沃尔沃": "Volvo", "捷豹": "Jaguar", "路虎": "Land Rover",
    "雷克萨斯": "Lexus", "英菲尼迪": "Infiniti", "讴歌": "Acura",
    "马自达": "Mazda", "三菱": "Mitsubishi", "斯巴鲁": "Subaru",
    "铃木": "Suzuki", "五十铃": "Isuzu", "福特": "Ford", "雪佛兰": "Chevrolet",
    "别克": "Buick", "凯迪拉克": "Cadillac", "吉普": "Jeep", "标致": "Peugeot",
    "雪铁龙": "Citroën", "雷诺": "Renault", "菲亚特": "Fiat",
    "阿尔法罗密欧": "Alfa Romeo", "玛莎拉蒂": "Maserati", "法拉利": "Ferrari",
    "兰博基尼": "Lamborghini", "宾利": "Bentley", "劳斯莱斯": "Rolls-Royce",
    "阿斯顿马丁": "Aston Martin", "迈凯伦": "McLaren", "布加迪": "Bugatti",
    "斯柯达": "Skoda", "西雅特": "SEAT", "达契亚": "Dacia",
    "欧拉": "ORA", "艾瑞泽": "Arrizo",   # Chery Arrizo (全新艾瑞泽 7 = new Arrizo 7)
    "神行者": "Freelander", "魏牌": "Wey", "智跑": "Kia",
    # Japanese katakana/kanji brand names
    "トヨタ": "Toyota", "ホンダ": "Honda", "ニッサン": "Nissan",
    "日産": "Nissan", "マツダ": "Mazda", "スバル": "Subaru",
    "スズキ": "Suzuki", "三菱": "Mitsubishi", "ダイハツ": "Daihatsu",
    "いすゞ": "Isuzu", "レクサス": "Lexus", "インフィニティ": "Infiniti",
    "アキュラ": "Acura", "ランボルギーニ": "Lamborghini",
    "フェラーリ": "Ferrari", "ポルシェ": "Porsche", "メルセデス": "Mercedes-Benz",
    "アウディ": "Audi", "フォルクスワーゲン": "Volkswagen",
    "ヒュンダイ": "Hyundai", "キア": "Kia", "テスラ": "Tesla",
    "ビーワイディー": "BYD", "ジーカー": "Zeekr",
    # Korean brand names
    "현대": "Hyundai", "기아": "Kia", "제네시스": "Genesis",
    "테슬라": "Tesla", "비야디": "BYD", "지커": "Zeekr",
    "토요타": "Toyota", "혼다": "Honda", "닛산": "Nissan",
    "폭스바겐": "Volkswagen", "아우디": "Audi", "포르쉐": "Porsche",
    "메르세데스": "Mercedes-Benz", "벤츠": "Mercedes-Benz",
    "볼보": "Volvo", "르노": "Renault", "푸조": "Peugeot",
    "샤오펑": "XPeng", "니오": "NIO", "샤오미": "Xiaomi",
    # Arabic/Persian brand names (2026-12-28; script variants folded by
    # normalize_arabic_script in detect_brand, so Saudi هيونداي and
    # Persian هیوندای are the same alias). Only brands with an OEM/social
    # registry entry can be detected; Ceer/Kerman/Bahman/Zamyad/Modiran
    # registry entries were added with this block.
    "تويوتا": "Toyota", "هيونداي": "Hyundai", "كيا": "Kia",
    "نيسان": "Nissan", "هوندا": "Honda", "مازدا": "Mazda",
    "سوزوكي": "Suzuki", "ميتسوبيشي": "Mitsubishi", "سوبارو": "Subaru",
    "لكزس": "Lexus", "إنفينيتي": "Infiniti", "جينيسيس": "Genesis",
    "فورد": "Ford", "شيفروليه": "Chevrolet", "جي إم سي": "GMC",
    "كاديلاك": "Cadillac", "بيوك": "Buick", "جيب": "Jeep",
    "دودج": "Dodge", "رام": "Ram", "كرايسلر": "Chrysler",
    "تسلا": "Tesla", "تيسلا": "Tesla", "ريفيان": "Rivian",
    "لوسيد": "Lucid",
    "فولكس واجن": "Volkswagen", "فولكس فاجن": "Volkswagen",
    "أودي": "Audi", "بي إم دبليو": "BMW", "بی ام و": "BMW",
    "مرسيدس بنز": "Mercedes-Benz", "مرسدس": "Mercedes-Benz",
    "مرسيدس": "Mercedes-Benz", "بورش": "Porsche",
    "لاند روفر": "Land Rover", "رنج روفر": "Land Rover",
    "جاكوار": "Jaguar", "فولفو": "Volvo", "بيجو": "Peugeot",
    "سيتروين": "Citroën", "رينو": "Renault", "فيات": "Fiat",
    "ألفا روميو": "Alfa Romeo", "مازيراتي": "Maserati",
    "فيراري": "Ferrari", "لامبورغيني": "Lamborghini",
    "بنتلي": "Bentley", "رولز رويس": "Rolls-Royce",
    "أستون مارتن": "Aston Martin", "مكلارين": "McLaren",
    "سكودا": "Skoda", "داسيا": "Dacia", "أوبل": "Opel",
    "بي واي دي": "BYD", "جيلي": "Geely", "شيري": "Chery",
    "شانجان": "Changan", "هافال": "Haval", "جريت وول": "Great Wall",
    "إم جي": "MG", "جيتور": "Jetour", "إكسيد": "Exeed",
    "هونغتشي": "Hongqi", "زيكر": "Zeekr", "شاومي": "Xiaomi",
    "إكس بنغ": "XPeng", "دونغ فنغ": "Dongfeng", "بايك": "BAIC",
    "سايك": "SAIC", "ماكسوس": "Maxus", "فاو": "FAW",
    "أيتو": "AITO", "توغ": "Togg",
    # Persian spellings / Iran + Saudi regional brands
    "ایران خودرو": "Iran Khodro", "سایپا": "SAIPA",
    "پارس خودرو": "Pars Khodro", "کرمان موتور": "Kerman Motor",
    "بهمن موتور": "Bahman Motor", "زامیاد": "Zamyad",
    "مدیران خودرو": "Modiran", "سیر موتورز": "Ceer",
    "چانگان": "Changan", "چری": "Chery", "جیلی": "Geely",
    "فولکس واگن": "Volkswagen", "آئودی": "Audi",
    "مرسدس بنز": "Mercedes-Benz", "پژو": "Peugeot",
    "رنو": "Renault", "ولوو": "Volvo", "بایک": "BAIC",
    "هایما": "Haima", "لاماری": "Lamari", "فیدلیتی": "Fidelity",
    "دیگنیتی": "Dignity",
    # China joint ventures (2026-12-28): the compound JV name must win
    # over the Chinese parent alone — earliest-mention matching otherwise
    # attributes "FAW-VW ID. AURA L5" to FAW, "GAC Toyota bZ3X" to GAC and
    # 一汽-大众/上汽大众 headlines to FAW/SAIC. The entry brand is the
    # foreign brand; classify_release() adds market CN for JV compounds.
    # Ambiguous parents (SAIC-GM 上汽通用, DPCA 神龙汽车) are deliberately
    # unmapped: the named sub-brand (Buick/Cadillac/Peugeot...) decides.
    "faw-volkswagen": "Volkswagen", "faw-vw": "Volkswagen",
    "faw volkswagen": "Volkswagen", "saic volkswagen": "Volkswagen",
    "saic-volkswagen": "Volkswagen", "saic vw": "Volkswagen",
    "volkswagen anhui": "Volkswagen",
    "faw-audi": "Audi", "faw audi": "Audi", "saic audi": "Audi",
    "saic-audi": "Audi", "bmw brilliance": "BMW",
    "beijing benz": "Mercedes-Benz",
    "gac toyota": "Toyota", "faw toyota": "Toyota",
    "gac honda": "Honda", "dongfeng honda": "Honda",
    "dongfeng nissan": "Nissan", "changan ford": "Ford",
    "changan mazda": "Mazda", "beijing hyundai": "Hyundai",
    "yueda kia": "Kia", "dongfeng kia": "Kia",
    "dongfeng peugeot": "Peugeot", "dongfeng citroen": "Citroën",
    "dongfeng citroën": "Citroën", "gac mitsubishi": "Mitsubishi",
    "saic-gm-wuling": "Wuling", "saic gm wuling": "Wuling",
    "一汽大众": "Volkswagen", "一汽-大众": "Volkswagen",
    "上汽大众": "Volkswagen", "一汽奥迪": "Audi", "上汽奥迪": "Audi",
    "华晨宝马": "BMW", "北京奔驰": "Mercedes-Benz",
    "广汽丰田": "Toyota", "一汽丰田": "Toyota", "汉兰达": "Toyota",
    "广汽本田": "Honda", "东风本田": "Honda", "东风日产": "Nissan",
    "长安福特": "Ford", "长安马自达": "Mazda", "北京现代": "Hyundai",
    "悦达起亚": "Kia", "东风悦达起亚": "Kia",
    "东风标致": "Peugeot", "东风雪铁龙": "Citroën",
    "广汽三菱": "Mitsubishi", "上汽通用五菱": "Wuling",
    "上汽通用凯迪拉克": "Cadillac", "上汽通用别克": "Buick",
    "上汽通用雪佛兰": "Chevrolet",
    "一汽红旗": "Hongqi", "一汽奔腾": "Bestune", "一汽捷达": "Jetta",
    "捷达": "Jetta", "东风启辰": "Venucia", "启辰": "Venucia",
    "华晨": "Brilliance", "金杯": "Brilliance",
}
# JV compound aliases (subset of BRAND_ALIASES): a model announced under
# one of these names is a China-market car by construction, so
# classify_release() marks market CN unless it is a world premiere /
# showcar. Kept explicit so plain parent mentions （一汽 personnel news)
# do not invent a market.
_JV_COMPOUND_ALIASES = {
    "faw-volkswagen", "faw-vw", "faw volkswagen", "saic volkswagen",
    "saic-volkswagen", "saic vw", "volkswagen anhui", "faw-audi",
    "faw audi", "saic audi", "saic-audi", "bmw brilliance",
    "beijing benz", "gac toyota", "faw toyota", "gac honda",
    "dongfeng honda", "dongfeng nissan", "changan ford",
    "changan mazda", "beijing hyundai", "yueda kia", "dongfeng kia",
    "dongfeng peugeot", "dongfeng citroen", "dongfeng citroën",
    "gac mitsubishi", "saic-gm-wuling", "saic gm wuling",
    "一汽大众", "一汽-大众", "上汽大众", "一汽奥迪", "上汽奥迪",
    "华晨宝马", "北京奔驰", "广汽丰田", "一汽丰田", "广汽本田",
    "东风本田", "东风日产", "长安福特", "长安马自达", "北京现代",
    "悦达起亚", "东风悦达起亚", "东风标致", "东风雪铁龙", "广汽三菱",
    "上汽通用五菱", "上汽通用凯迪拉克", "上汽通用别克",
    "上汽通用雪佛兰", "一汽红旗", "一汽奔腾", "一汽捷达", "东风启辰",
}
# Alias lookup on folded Arabic script (هيونداي in a Saudi headline,
# هیوندای in the alias table — same brand after folding).
_BRAND_ALIASES_FOLDED = {normalize_arabic_script(k.lower()): v
                         for k, v in BRAND_ALIASES.items()}


def _alias_canonical_brand(alias: str) -> str:
    return _BRAND_ALIASES_FOLDED.get(
        normalize_arabic_script(alias.lower()), alias)


# Brand names that are also ordinary words: only count them when written
# like a brand (not lowercase) and followed by a model-ish token, so
# "smart SUV" / "mini hatchback" / "tank capacity" are not brand mentions.
_GENERIC_BRAND_WORDS = {"smart", "mini", "tank", "ora", "alpine", "karma",
                        "lotus", "ram", "ds", "century", "morgan", "freelander"}


# Canonical display names: the registry still says "Xiaomi Auto" / "Ora",
# but entries show "Xiaomi" / "ORA" (2026-12-26 cleanup). Normalising at
# detection/attribution time keeps new entries consistent with cleaned
# data without editing sources.json.
_BRAND_DISPLAY = {"xiaomi auto": "Xiaomi", "xiaomi": "Xiaomi",
                  "ora": "ORA", "denza": "Denza",
                  # Alpina is BMW Alpina since 1 Jan 2026 (official BMW
                  # Group luxury sub-brand, Timo 2026-12-27).
                  "alpina": "BMW Alpina", "bmw alpina": "BMW Alpina",
                  "trumpchi": "GAC Trumpchi", "gac": "GAC Group",
                  "seres group": "Seres Group"}


def normalize_brand_name(brand: str | None) -> str:
    brand = (brand or "").strip()
    return _BRAND_DISPLAY.get(brand.lower(), brand)


# Sub-brands whose model in the headline determines the entry brand even
# when the parent is named first: "BYD to launch Denza Z" / "BYD's Denza Z"
# is a Denza, "长城ORA 5" is an ORA, not a BYD/Great Wall. Only these two:
# Tank/Freelander keep their existing attribution (Great Wall/Chery) when
# the parent leads, and dedupe canonicalises them either way.
_SUB_BRAND_PARENTS = {"Denza": "BYD", "Fangchengbao": "BYD",
                      "Yangwang": "BYD", "Firefly": "NIO", "Onvo": "NIO",
                      # "Geely's Lynk & Co to launch ..." is a Lynk & Co
                      # entry, not generic Geely (night crawl
                      # 2026-12-31); registry: official Geely sub-brand.
                      "Lynk & Co": "Geely",
                      "ORA": "Great Wall",
                      "BMW Alpina": "BMW", "Freelander": "Chery",
                      "Tank": "Great Wall", "Mini": "BMW",
                      "Jeep": "Stellantis", "Ram": "Stellantis",
                      "Dodge": "Stellantis", "Chrysler": "Stellantis",
                      "Peugeot": "Stellantis", "Citroën": "Stellantis",
                      "Opel": "Stellantis", "Fiat": "Stellantis",
                      "Alfa Romeo": "Stellantis", "Maserati": "Stellantis",
                      "Lancia": "Stellantis", "Vauxhall": "Stellantis",
                      "DS Automobiles": "Stellantis",
                      "Chevrolet": "General Motors",
                      "Cadillac": "General Motors", "GMC": "General Motors",
                      "Buick": "General Motors", "Lincoln": "Ford",
                      "GAC Trumpchi": "GAC Group", "Aion": "GAC Group",
                      "Hyptec": "GAC Group",
                      # HIMA brands belong to their owners, HIMA is the
                      # alliance only (Timo 2026-12-30).
                      "AITO": ("Seres", "Seres Group", "HIMA"),
                      "AIVA": ("Seres", "Seres Group"),
                      "Luxeed": ("Chery", "HIMA"),
                      "Stelato": ("BAIC", "HIMA"),
                      "Maextro": ("JAC", "HIMA"),
                      "Shangjie": ("SAIC", "HIMA")}
_SUB_BRAND_PATTERNS = {
    "Denza": re.compile(r"\bDenza\s+(?=[A-Z0-9])|腾势\s*(?=[A-Za-z0-9])"),
    # "BYD Fang Cheng Bao launches Tai 9" / "Nio Firefly unveils Glow Rod"
    # are sub-brand entries, not generic BYD/NIO (audit 2026-12-30).
    "Fangchengbao": re.compile(r"\bFang\s?Cheng\s?Bao\s+(?=[A-Za-z0-9])|方程豹\s*(?=[A-Za-z0-9])"),
    "Yangwang": re.compile(r"\bYangwang\s+(?=[A-Za-z0-9])|仰望\s*(?=[A-Za-z0-9])"),
    "Firefly": re.compile(r"\bFirefly\s+(?=[A-Za-z0-9])|萤火虫\s*(?=[A-Za-z0-9])"),
    "Onvo": re.compile(r"\bOnvo\s+(?=[A-Za-z0-9])|乐道\s*(?=[A-Za-z0-9])"),
    # Unnamed model counts too: "Geely's Lynk & Co to launch its
    # first battery-swap model in 2027" (2026-12-31) — the word
    # after the sub-brand is the launch clause, not a model code.
    "Lynk & Co": re.compile(r"\bLynk\s*&\s*Co\s+(?=[A-Za-z0-9])|"
                            r"领克\s*(?=[A-Za-z0-9])"),
    "ORA": re.compile(r"(?<![A-Za-z0-9])ORA\s+(?=\d)|欧拉\s*(?=[A-Za-z0-9])"),
    "BMW Alpina": re.compile(r"\bALPINA\s+(?=[A-Z0-9])", re.IGNORECASE),
    "Freelander": re.compile(r"\bFreelander\s+(?=\d)|神行者\s*(?=\d)"),
    "Tank": re.compile(r"\bTank\s+(?=\d)"),
    # Multi-brand parent feeds (BMW Group, Stellantis NA, GM): the child
    # brand named with a model is the entry's brand (2026-12-27 gaps).
    "Mini": re.compile(r"\bMINI\s+(?=[A-Z0-9])"),
    "Jeep": re.compile(r"\bJeep®?\s+(?:Brand\s+)?(?=[A-Z0-9])"),
    "Ram": re.compile(r"\bRam\s+(?=[A-Z0-9])"),
    "Dodge": re.compile(r"\bDodge\s+(?=[A-Z0-9])"),
    "Chrysler": re.compile(r"\bChrysler\s+(?=[A-Z0-9])"),
    "Peugeot": re.compile(r"\bPeugeot\s+(?=[A-Z0-9])"),
    "Citroën": re.compile(r"\bCitroën\s+(?=[A-Z0-9])"),
    "Opel": re.compile(r"\bOpel\s+(?=[A-Z0-9])"),
    "Fiat": re.compile(r"\bFiat\s+(?=[A-Za-z0-9])"),
    "Alfa Romeo": re.compile(r"\bAlfa Romeo\s+(?=[A-Za-z0-9])"),
    "Maserati": re.compile(r"\bMaserati\s+(?=[A-Za-z0-9])"),
    "Lancia": re.compile(r"\bLancia\s+(?=[A-Za-z0-9])"),
    "Vauxhall": re.compile(r"\bVauxhall\s+(?=[A-Za-z0-9])"),
    "DS Automobiles": re.compile(r"\bDS\s+(?=\d)"),
    "Chevrolet": re.compile(r"\bChevrolet\s+(?=[A-Za-z0-9])|雪佛兰\s*(?=[A-Za-z0-9])"),
    "Cadillac": re.compile(r"\bCadillac\s+(?=[A-Za-z0-9])|凯迪拉克\s*(?=[A-Za-z0-9])"),
    "GMC": re.compile(r"\bGMC\s+(?=[A-Za-z0-9])"),
    "Buick": re.compile(r"\bBuick\s+(?=[A-Za-z0-9])|别克\s*(?=[A-Za-z0-9])|(?<![A-Za-z0-9])GL8(?![A-Za-z0-9])"),
    "Lincoln": re.compile(r"\bLincoln\s+(?=[A-Za-z0-9])"),
    "GAC Trumpchi": re.compile(r"\bTrumpchi\s+(?=[A-Za-z0-9])|"
                              r"传祺\s*(?=[A-Za-z0-9])"),
    "Aion": re.compile(r"\bAion\s+(?=[A-Za-z0-9])|埃安\s*(?=[A-Za-z0-9])"),
    "Hyptec": re.compile(r"\bHyptec\s+(?=[A-Za-z0-9])|昊铂\s*(?=[A-Za-z0-9])"),
    "AITO": re.compile(r"\bAITO\s+(?=[A-Za-z0-9])|问界\s*(?=[A-Za-z0-9])"),
    "AIVA": re.compile(r"\bAIVA\s+(?=[A-Za-z0-9])"),
    "Luxeed": re.compile(r"\bLuxeed\s+(?=[A-Za-z0-9])|智界\s*(?=[A-Za-z0-9])"),
    "Stelato": re.compile(r"\bStelato\s+(?=[A-Za-z0-9])|享界\s*(?=[A-Za-z0-9])"),
    "Maextro": re.compile(r"\bMaextro\s+(?=[A-Za-z0-9])|尊界\s*(?=[A-Za-z0-9])"),
    "Shangjie": re.compile(r"\bShangjie\s+(?=[A-Za-z0-9])|尚界\s*(?=[A-Za-z0-9])"),
}


def _registered_brand_country(brand: str, sources: list[dict]) -> str | None:
    for source in sources:
        if source.get("type") not in ("oem", "social"):
            continue
        names = [normalize_brand_name(a.strip())
                 for a in source["brand"].split(" / ")]
        if brand in names or normalize_brand_name(source["brand"]) == brand:
            return source["country"]
    return None


def _sub_brand_override(text: str, brand: str, brand_end: int,
                        sources: list[dict]) -> tuple[str, str] | None:
    """(sub-brand, country) when `text` names a sub-brand model of `brand`
    ("BYD's Denza Z"), else None. A model candidate between the parent
    mention and the sub-brand ("BYD Seal 08 ..., following Denza Z")
    means the parent model is the subject, so no override."""
    for sub, parent in _SUB_BRAND_PARENTS.items():
        parents = parent if isinstance(parent, tuple) else (parent,)
        if normalize_brand_name(brand) not in parents:
            continue
        m = _SUB_BRAND_PATTERNS[sub].search(text)
        if not m or m.start() < brand_end:
            continue
        if _model_candidates(text[brand_end:m.start()]):
            continue
        country = _registered_brand_country(sub, sources)
        if country:
            return (sub, country)
    return None


# Brand classification (assets/brands.json brandType, Timo 2026-12-27):
# official performance sub-brands and independent tuners are named brands
# of their own, even though they have no OEM feed in sources.json. A
# headline naming one ("Brabus 800 based on the Mercedes-AMG G63",
# "Mercedes-AMG GT debuts") is that brand's entry, not the base OEM's.
# Patterns are deliberately explicit: "AMG Line" trim or a bare "M3"
# model name does NOT rebrand a Mercedes/BMW entry.
_SPECIAL_BRANDS = [
    # (pattern, brand, country, brandType)
    (r"\bBrabus\s+(?=[A-Z0-9])", "Brabus", "Germany", "independent_tuner"),
    (r"\bMansory\s+(?=[A-Z0-9])", "Mansory", "Germany", "independent_tuner"),
    (r"\bAbt\s+(?:Sportsline\s+)?(?=[A-Z0-9])", "Abt Sportsline", "Germany", "independent_tuner"),
    (r"\bTechArt\s+(?=[A-Z0-9])", "TechArt", "Germany", "independent_tuner"),
    (r"\bNovitec\s+(?=[A-Z0-9])", "Novitec", "Germany", "independent_tuner"),
    (r"\bHamann\s+(?=[A-Z0-9])", "Hamann", "Germany", "independent_tuner"),
    (r"\bAC\s+Schnitzer\s+(?=[A-Z0-9])", "AC Schnitzer", "Germany", "independent_tuner"),
    (r"\bGemballa\s+(?=[A-Z0-9])", "Gemballa", "Germany", "independent_tuner"),
    (r"\bSinger\s+(?=[A-Z0-9])", "Singer", "United States", "independent_tuner"),
    (r"\bGunther\s+Werks\s+(?=[A-Z0-9])", "Gunther Werks", "United States", "independent_tuner"),
    (r"\bMercedes-AMG\s+(?=[A-Z0-9])", "Mercedes-AMG", "Germany", "performance_subbrand"),
    (r"\bBMW\s+M\s+(?=[A-Z0-9])", "BMW M", "Germany", "performance_subbrand"),
    (r"\bAudi\s+Sport\s+(?=[A-Z0-9])", "Audi Sport", "Germany", "performance_subbrand"),
    (r"\bHyundai\s+N\s+(?=[A-Z0-9])", "Hyundai N", "South Korea", "performance_subbrand"),
    (r"\b(?:Toyota\s+)?Gazoo\s+Racing\s+(?=[A-Z0-9])", "Toyota Gazoo Racing", "Japan", "performance_subbrand"),
    (r"\bFord\s+Performance\s+(?=[A-Z0-9])", "Ford Performance", "United States", "performance_subbrand"),
    (r"\bAbarth\s+(?=[A-Z0-9])", "Abarth", "Italy", "performance_subbrand"),
    (r"\bNismo\s+(?=[A-Z0-9])", "Nismo", "Japan", "performance_subbrand"),
]
_SPECIAL_BRAND_RES = [(re.compile(pat), brand, country, btype)
                      for pat, brand, country, btype in _SPECIAL_BRANDS]
TUNER_BRANDS = {brand for _, brand, _, t in _SPECIAL_BRANDS
                if t == "independent_tuner"}
PERFORMANCE_BRANDS = {brand for _, brand, _, t in _SPECIAL_BRANDS
                      if t == "performance_subbrand"}


def _special_brand(text: str) -> tuple[str, str] | None:
    """(brand, country) when `text` names a tuner / performance
    sub-brand model; earliest mention wins."""
    best = None
    for regex, brand, country, _ in _SPECIAL_BRAND_RES:
        m = regex.search(text)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), brand, country)
    return (best[1], best[2]) if best else None



_BRAND_ALIAS_CACHE: dict = {}


def _brand_alias_patterns(sources: list[dict]):
    """Compiled (regex, alias, brand, country) for every OEM/social
    brand alias, cached per sources list. detect_brand() runs per
    feed item and now per entry in merge sanitation; rebuilding the
    alias regexes each call made that minutes-slow."""
    key = id(sources)
    cached = _BRAND_ALIAS_CACHE.get(key)
    if cached is not None and cached[0] is sources:
        return cached[1]
    patterns = []
    for source in sources:
        # OEM press feeds and official social channels (e.g. YouTube)
        # both register their brand; news outlets never do.
        if source.get("type") not in ("oem", "social"):
            continue
        aliases = [a.strip() for a in source["brand"].split(" / ")]
        canonical = {normalize_brand_name(a) for a in aliases}
        canonical.add(normalize_brand_name(source["brand"]))
        aliases += [a for a, canon in BRAND_ALIASES.items()
                    if normalize_brand_name(canon) in canonical]
        for alias in aliases:
            alias = normalize_arabic_script(alias)
            # Trailing digits allowed (MG4-style model names). A native
            # alias glued to a Latin model code is the normal CJK
            # headline shape (宝马i3, 红旗EHS4), so no trailing block.
            trailing = r"(?![A-Za-z])" if alias.isascii() else ""
            if re.search(r"[؀-ۿ]", alias):
                # Arabic alias must not match inside a longer word
                # (رام in ترامپ, جیب in عجیب, فاو in تفاوت); the
                # attached prefixes و/ال (وهيونداي, الهيونداي) are ok.
                pattern = (r"(?<![A-Za-z0-9\-؀-ۿ])(?:و|ال)?"
                           + re.escape(alias) + r"(?![؀-ۿ])")
            else:
                pattern = (r"(?<![A-Za-z0-9-])" + re.escape(alias)
                           + trailing)
            patterns.append((re.compile(pattern, re.IGNORECASE), alias,
                             normalize_brand_name(
                                 _alias_canonical_brand(alias)),
                             source["country"]))
    _BRAND_ALIAS_CACHE.clear()
    _BRAND_ALIAS_CACHE[key] = (sources, patterns)
    return patterns


def detect_brand(text: str, sources: list[dict]) -> tuple[str, str] | None:
    """Find a known OEM brand in a news headline/summary.

    News feeds (CnEVPost, Electrek, ...) cover many manufacturers, so the
    entry's brand must come from the article, not the outlet. Returns
    (brand, brandCountry) for the earliest mention (longest alias wins ties),
    or None when no known brand is mentioned. Brand names are canonical
    display names (Xiaomi, not Xiaomi Auto; ORA, not Ora), and a named
    sub-brand model overrides its parent (BYD's Denza Z -> Denza).
    """
    special = _special_brand(text)
    if special:
        return special
    text = normalize_arabic_script(text)
    # Comparison brands must not claim the entry (2026-12-28:
    # "Audi-resembling Chery Arrizo 7", "Tesla FSD-like ... BYD"):
    # blank "<brand>-resembling/-like/-rival" and "resembling/like/
    # erinnert an <brand>" mentions; the subject brand remains.
    text = re.sub(r"\b[A-Za-z][A-Za-z& .-]{1,24}?-(?:resembling|like|rival|"
                  r"beating|inspired)\b",
                  lambda m: " " * len(m.group(0)), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:resembling|looks like|erinnert an|ähnelt|"
                  r"inspired by)\s+(?:the\s+|a\s+|an\s+|einen?\s+)?"
                  r"[A-Z][A-Za-z&.-]+",
                  lambda m: " " * len(m.group(0)), text, flags=re.IGNORECASE)
    # 2026-12-29: "目标超越法拉利！长城首款超级跑车..." — the brand a
    # maker aims to surpass/benchmark （超越/对标/媲美/比肩, surpass/
    # beat/outperform) is the comparison target, not the subject.
    # Blank verb + known brand alias only, keeping any subject text
    # glued behind it ("超越法拉利的长城超跑" keeps 长城）.
    _known = {a.lower() for a in BRAND_ALIASES} | {
        (s.get("brand") or "").lower() for s in sources}

    def _blank_target(m: re.Match) -> str:
        verb, target = m.group(1), m.group(2)
        for alias in sorted(_known, key=len, reverse=True):
            if alias and target.lower().startswith(alias):
                keep = target[len(alias):]
                return " " * (len(verb) + len(alias)) + keep
        return m.group(0)

    text = re.sub(r"((?:目标)?(?:超越|对标|媲美|比肩)\s*)"
                  r"([A-Za-z][A-Za-z& .-]{1,20}|[一-鿿]{2,8})",
                  _blank_target, text)
    text = re.sub(r"(\b(?:surpass(?:ing|es)?|beat(?:ing|s)?|"
                  r"outperform(?:ing|s)?|takes on)\s+(?:the\s+)?)"
                  r"([A-Z][A-Za-z&.-]+(?:\s[A-Z][A-Za-z&.-]+)?)",
                  _blank_target, text, flags=re.IGNORECASE)
    # Ambiguous JV parents (SAIC-GM 上汽通用 builds Cadillac/Buick/
    # Chevrolet, DPCA 神龙汽车 builds Peugeot/Citroën): blank the bare
    # compound so the named sub-brand decides instead of the parent.
    # Compound aliases with the sub-brand attached （上汽通用别克） are
    # longer and unaffected (negative lookahead).
    text = re.sub(r"SAIC[- ]GM(?![- ]Wuling)|上汽通用(?![凯别雪五])|"
                  r"神龙汽车|(?<![A-Za-z])DPCA(?![A-Za-z])",
                  lambda m: " " * len(m.group(0)), text, flags=re.IGNORECASE)
    best = None  # (position, -len(alias), brand, country, end)
    for regex, alias, brand, country in _brand_alias_patterns(sources):
        m = regex.search(text)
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
        cand = (m.start(), -len(alias), brand, country, m.end())
        if best is None or cand[:2] < best[:2]:
            best = cand
    if best is None:
        if re.search(r"\bID\.\s?[A-Za-z0-9]", text):
            return ("Volkswagen", "Germany")
        return None
    return (_sub_brand_override(text, best[2], best[4], sources)
            or (best[2], best[3]))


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
# no LLM: prefer explicit model patterns and short Latin/digit tokens near
# the brand, translate known native-script model aliases, and validate the
# result with _clean_model(). A headline fragment must never become the
# model (2026-12-26 cleanup: "to launch Denza Z electric supercar",
# "'s Denza Z", long native-script strings, Italian/Indonesian roundups):
# when no clean model token exists, model_from_title() returns "" and
# crawl() skips the candidate -- except a strong OEM world premiere, which
# becomes model="Unknown model" at rumour confidence (see crawl()).

# Words that are never part of a model name (headline verbs, descriptors).
_NON_MODEL_WORDS = {
    "the", "a", "an", "new", "first", "next", "all-new", "all", "electric",
    "rmb", "rs", "pln", "eur", "usd", "gbp", "cny", "jpy", "krw", "top", "go", "on", "event", "january", "february",
    "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "ces", "year", "years",
    "stretched", "six-seat", "seven-seat", "five-seat", "joint", "brand",
    "suv", "suvs", "sedan", "hatchback", "coupe", "convertible", "wagon",
    "pickup", "truck", "van", "racer", "police", "concept", "production",
    "version", "edition", "series", "model", "models", "flagship",
    # Roundup / headline words in other feed languages (IT/FR/ES/ID):
    # "Novità 2027 Lancia, i nuovi modelli", "Suzuki Fronx Terbaru ...",
    # "Subaru Bakal Luncurkan Mobil ..." (mobil = car, no model named).
    "novità", "novita", "nouveautés", "nouveautes", "novedades", "nuovi",
    "modelli", "nouveaux", "modèles", "modelos", "awal", "bakal",
    "luncurkan", "diluncurkan", "meluncur", "mobil", "listrik", "terbaru",
    "kepergok", "dites", "lagi", "kini", "wujudnya", "spirit", "lives",
    "celebration", "heritage", "venture", "automotive", "get", "gets",
    "has", "have", "will", "with", "from", "for", "and", "the",
    "opens", "presents", "introduces", "announces", "shows", "brings",
    "motor", "company", "south", "africa", "global", "india",
    "lifestyle", "innovation", "factory", "considers", "hosts",
    "engineer", "expansion", "deal", "auto", "automobile",
    "makes", "takes", "goes", "times",
    # Headline verb phrases (2026-12-29: "Genesis Is Already Building
    # Its Cadillac Escalade IQ Rival" became model "Is Already"; the
    # real model GV90 was named in the summary).
    "is", "are", "was", "were", "already", "building", "builds",
    "built", "its", "it", "this", "that",
    # Announcement verbs / attribution (2026-12-29: "Mercedes-Benz
    # Confirms 5 Launches ..." became model "Confirms 5" instead of
    # the GLB named in the summary; "Ferrari Enzo Designer Has a New
    # Supercar" became "Enzo Designer" instead of Kode28).
    "confirms", "confirm", "confirmed", "designer", "designers",
    "debuting", "arrived", "arrives", "coming", "evs", "fsd", "autopilot",
}
# Clause starters: everything from here on is headline, not model name.
_CLAUSE_CUT = re.compile(
    r"\s+(?:ahead of|despite|as|with|without|for|in|on|at|to|from|after|"
    r"before|during|by|becomes|become|is|are|was|will|now|targets?|"
    r"plans?|says?|said|unveils?|reveals?|launches?|debuts?|ships?|"
    r"costs?|gets?|goes|coming|arrives?|reportedly|allegedly|"
    r"feiert|kommt|startet|"
    r"enthüllt|stellt|präsentiert|"
    r"terbaru|kepergok|dites|bakal|luncurkan|diluncurkan|meluncur|"
    r"in arrivo|nuovi modelli|nouveaux modèles|nuevos modelos)\b.*$",
    re.IGNORECASE)

_MODEL_PATTERNS = [
    # Tesla-style: "Model Y L", "Model 3"
    (re.compile(r"\bModel\s+[A-Z0-9](?:\s+[A-Z])?\b"), 100),
    # VW-style: "ID. Buzz", "ID.4", "ID. Golf", "ID. Every1" (trailing
    # digit belongs to the name; without it "Every1" truncated to the
    # phantom model "ID. Every", 2026-12-30).
    (re.compile(r"(?<![A-Za-z0-9])ID\.\s?[A-Z][a-z]+\d?|(?<![A-Za-z0-9])ID\.\d\b"), 95),
    # VW China JV series: "ID. AURA L5" (FAW-VW), "ID. ERA 9X"
    # (SAIC-VW), "ID. UNYX 08" (VW Anhui) — series + code, not just "L5".
    (re.compile(r"(?<![A-Za-z0-9])ID\.\s?(?:AURA|ERA|UNYX|EVO)\s?[A-Z0-9]{1,3}(?![A-Za-z0-9])"), 97),
    # ALL-CAPS name + trim word: "EADO PLUS" (Changan Saudi launch)
    (re.compile(r"\b[A-Z]{3,}\s+(?:PLUS|PRO|MAX|ULTRA)\b"), 88),
    # Hyphen codes: "CX-6e" (Changan Mazda), "CR-V", "NX7" style suffixes.
    (re.compile(r"\b[A-Z]{1,3}-\d[A-Za-z]?\b|\b[A-Z]{2}-[A-Z]\b"), 84),
    # Named + number (+ suffix): "Tank 700 GF", "Freelander 8", "Ti 7",
    # "Seal 08", "Golf 8" — number must not be a year.
    (re.compile(r"\b[A-Z][a-zA-Z]{1,14}\s+(?!(?:19|20)\d\d\b)\d{1,4}"
                r"(?:\s+[A-Z]{1,3})?\b"), 90),
    (re.compile(r"\b\d{3}\s+[A-Z][a-z]{2,14}\b"), 88),
    # Alphanumeric codes: "R2", "MG4", "ET9", "7GT", "9X"
    (re.compile(r"\b[A-Z]{1,3}\d{1,3}[A-Za-z]{0,2}\b|\b\d[A-Z]{1,3}\b"), 80),
    # Mixed-case codes without space: "Ti7", "Seal08", "Ioniq9"
    (re.compile(r"\b[A-Z][a-z]{1,10}\d{1,4}[A-Za-z]{0,2}\b"), 85),
    # Codes glued to CJK text: 极氪001, 红旗EHS4, 东风日产NX7, AIVA ME7
    (re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,4}\d{1,4}[A-Za-z]{0,2}(?![A-Za-z0-9])"), 84),
    (re.compile(r"(?<=[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af])\d{3,4}(?![\d年月日])"), 70),
    (re.compile(r"(?<![\dA-Za-z,])(?:0\d\d|[1-9]\d\d)(?![\dA-Za-z])"), 82),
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
            if re.fullmatch(r"Q[1-4]|H[12]", cand, re.IGNORECASE):
                continue  # quarter/half is a date, not a model (Li Auto Q1)
            if re.match(r"-(?:seater|seat|door|speed|inch|litre|liter)\b",
                        text[m.end():m.end() + 10], re.IGNORECASE):
                continue  # "Beacon 7-Seater": seat count, not "Beacon 7"
            if re.match(r"\s*(?:%|CV\b|cv\b|PS\b|hp\b|kW\b|km\b|万元|万辆|万|台\b|枚)",
                        text[m.end():m.end() + 8]) \
                    or text[max(0, m.start() - 2):m.start()] == "画像":
                continue  # "100% hybrid", "476 CV" are specs, not models;
                # 画像100枚 = "100 photos" gallery count became
                # "Mitsubishi 100" instead of Pajero (2026-12-30)
            if re.search(r"(?:new name for|formerly|previously|"
                         r"renamed from|old name)\s+(?:the\s+)?$",
                         text[max(0, m.start() - 24):m.start()],
                         re.IGNORECASE):
                continue  # the OLD name in a rename headline ("ID. Up –
                # new name for ID. Every1") is not the announced model
            if cand.isdigit() and (
                    re.match(r"[\s.,]\d{3}(?![\dA-Za-z])",
                             text[m.end():m.end() + 6])
                    or re.match(
                        r"\s*(?:złotych|zł|PLN|EUR|USD|GBP|CNY|JPY|RMB|"
                        r"euros?|dollars?|pounds?|yuan|€|\$|£|¥|元|万円|円)",
                        text[m.end():m.end() + 12], re.IGNORECASE)
                    or re.search(
                        r"(?:PLN|EUR|USD|GBP|CNY|JPY|RMB|€|\$|£|¥)\s*$",
                        text[max(0, m.start() - 6):m.start()],
                        re.IGNORECASE)):
                continue  # price, not a model ("389 900 złotych" became
                # Lexus "389" instead of TZ, 2026-12-29); grouped
                # thousands / adjacent currency mark a price. Bare
                # numeric models (Zeekr 009) carry neither.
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


# Known native-script model names -> Latin model name. Only names verified
# in real headlines; unknown native strings are rejected, never guessed.
_NATIVE_MODEL_ALIASES = {
    "艾瑞泽": "Arrizo",   # Chery Arrizo (全新艾瑞泽 7 = new Arrizo 7)
    "神行者": "Freelander",   # Chery-JLR Freelander (神行者8 = Freelander 8)
    "蓝山": "Lanshan",        # Wey Lanshan (二代蓝山 = 2nd-gen Lanshan)
    "海鲸": "Haijing",        # BYD Haijing flagship MPV
    "汉兰达": "Highlander",  # GAC Toyota Highlander (汉兰达9X)
    "英仕派": "Inspire",     # Dongfeng Honda Inspire (2027款英仕派)
    "セリカ": "Celica",       # Toyota GR Celica (GRセリカ)
    "パジェロ": "Pajero",     # Mitsubishi Pajero (新型パジェロ, 2026-12-30)
    "プロボックス": "Probox",  # Toyota Probox (2026-12-31)
    "レヴエルト": "Revuelto",  # Lamborghini Revuelto (レヴエルト SV)
    # Arabic/Persian transliterated model names (Saudi/Iran headlines
    # name the model in Arabic script: بدائل تويوتا لاندكروزر, سایپا آریانو)
    "لاندكروزر": "Land Cruiser", "لندكروزر": "Land Cruiser",
    "هايلوكس": "Hilux", "كامري": "Camry", "كورولا": "Corolla",
    "النترا": "Elantra", "سوناتا": "Sonata", "توسان": "Tucson",
    "سانتافيه": "Santa Fe", "فينيو": "Venue", "أكسنت": "Accent",
    "سبورتاج": "Sportage", "سورينتو": "Sorento", "باترول": "Patrol",
    "صني": "Sunny", "قشقايي": "Qashqai", "إكستريل": "X-Trail",
    "موستانج": "Mustang", "كورفيت": "Corvette",
    "إسكاليد": "Escalade", "سيلفرادو": "Silverado", "تاهو": "Tahoe",
    "يوكن": "Yukon", "رانجلر": "Wrangler", "ديفندر": "Defender",
    "جولف": "Golf", "باسات": "Passat", "تيغوان": "Tiguan",
    "أوكتافيا": "Octavia", "داستر": "Duster", "بيجستر": "Bigster",
    "تونالي": "Tonale", "ستلفيو": "Stelvio", "جوليا": "Giulia",
    "كايين": "Cayenne", "ماكان": "Macan", "باناميرا": "Panamera",
    "تايكان": "Taycan", "إمجراند": "Emgrand", "داشينج": "Dashing",
    "ديزاير": "Dzire", "السفن": "Alsvin",
    # Iranian domestic models (fa)
    "دنا": "Dena", "تارا": "Tara", "شاهین": "Shahin",
    "آریا": "Aria", "آریانو": "Aryano", "کوییک": "Quick",
    "ساینا": "Saina", "تیبا": "Tiba", "ری را": "Rira",
    "سفیر": "Safir", "سورن": "Soren", "رانا": "Rana",
    "فرانتلندر": "Frontlander", "کرولا": "Corolla",
}
_VERB_LEADERS = {
    "confirms", "confirm", "confirmed", "is", "are", "was", "were",
    "already", "building", "builds", "designer", "designers",
    "announces", "presents", "introduces", "shows", "brings",
    "opens", "makes", "takes", "goes", "gets", "has", "have", "will",
    "debuting", "arrived", "arrives", "coming",
}
_GENERIC_DESCRIPTORS = {
    "city", "car", "cars", "vehicle", "vehicles", "entry-level",
    "entry", "level", "small", "compact", "affordable", "cheapest",
    "budget", "family", "luxury", "sports", "sport",
}
# Words that mark a string as a headline fragment, not a model name:
# launch verbs, roundup vocabulary and generic descriptors in the feed
# languages. ("Concept" is allowed as a trailing word: "SxS Concept".)
_HEADLINE_WORDS = {
    "launch", "launches", "launched", "launching", "unveil", "unveils",
    "unveiled", "unveiling", "reveal", "reveals", "revealed", "debut",
    # 2026-12-29: "Mahindra Beacon Teased Again" became a duplicate
    # "Beacon Teased" entry; teaser verbs are headline, not model.
    "teased", "teaser", "teases", "teasing",
    "debuts", "premiere", "coming", "arrives", "arriving", "spied",
    "spotted", "reportedly", "allegedly", "supercar", "flagship",
    "novità", "novita", "nouveautés", "nouveautes", "novedades",
    "novelties", "nuovi", "modelli", "nouveaux", "modèles", "nuevos",
    "modelos", "models", "awal", "bakal", "luncurkan", "diluncurkan",
    "meluncur", "mobil", "listrik", "terbaru", "kepergok", "dites",
    "lagi", "kini", "wujudnya", "spirit", "lives", "celebration",
    "heritage", "venture", "automotive", "event", "sets", "to",
}
# Brand prefixes that are part of the conventional model name and stay:
# "Denza Z", "ORA 5 HEV", "Freelander 8", "Tank 700 GF". Other brand
# prefixes are stripped ("Zeekr 009" -> "009", "Honda CR-V" -> "CR-V").
_KEEP_BRAND_PREFIX = {"denza", "ora", "freelander", "tank"}
_NATIVE_RE = re.compile(r"[぀-ヿ㐀-鿿가-힯؀-ۿ]")


def _native_alias_model(text: str) -> str | None:
    """Known native model alias in text -> Latin model, keeping an adjacent
    Latin prefix/suffix code: GRセリカ -> GR Celica, 神行者8 -> Freelander 8,
    レヴエルト SV -> Revuelto SV, 海鲸全球首秀 -> Haijing."""
    text = normalize_arabic_script(text)
    for native, latin in sorted(_NATIVE_MODEL_ALIASES.items(),
                                key=lambda kv: -len(kv[0])):
        m = re.search(re.escape(normalize_arabic_script(native)), text)
        if not m:
            continue
        prefix = re.search(r"([A-Z]{1,3})\s*$", text[:m.start()])
        if prefix and prefix.group(1) in ("MPV", "SUV", "EV", "HEV", "PHEV"):
            prefix = None  # body/powertrain descriptor, not a trim prefix
        suffix = re.match(r"\s*(\d{1,3}|[A-Z]{1,3})(?![A-Za-z0-9])",
                          text[m.end():])
        parts = [prefix.group(1)] if prefix else []
        parts.append(latin)
        if suffix:
            parts.append(suffix.group(1))
        return " ".join(parts)
    return None


def _clean_model(model: str, brand: str = "") -> str:
    """Validate/normalise a model candidate; "" when it is a headline
    fragment rather than a model name. Rejects: >4 words, quotes or
    headline punctuation, launch verbs / roundup words, a bare year, and
    long native-script-only strings. Strips leading articles/descriptors
    and a redundant brand prefix, trailing body descriptors
    ("Beacon Electric SUV" -> "Beacon") and plural codes ("E5s" -> "E5").
    """
    s = re.sub(r"\s+", " ", model or "").strip(" ,:;–-")
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s).strip()  # "SxS Concept (Scion)"
    s = re.sub(r"^['’]s\s+", "", s)  # "'s Denza Z" fragment
    if not s or len(s) > 40:
        return ""
    # BMW Chinese series naming: 宝马5系曜影限量2000台 -> "5 Series".
    series = re.search(r"(?<![\dA-Za-z])(\d)\s*系", s)
    if series and (normalize_brand_name(brand) == "BMW"
                   or "宝马" in s or s[0].isdigit()):
        return f"{series.group(1)} Series"
    native = _native_alias_model(s)
    if native:
        # The alias is the model; surrounding native headline text is not.
        # (A long Latin headline merely mentioning the alias is still a
        # fragment, e.g. "to launch Haijing electric supercar".)
        if len(s.split()) <= 4 and not _HEADLINE_WORDS.intersection(
                w.lower().strip(".,:;") for w in s.split()):
            return native
        return ""
    if re.search(r"[\"“”«»『』「」…%]|[,:;?!]", s):
        return ""  # quoted headline / clause punctuation / a percentage
        # ("命中率 25%" is a scorecard, never a model name, 2026-12-29)
    s = re.sub(r"^(?:all-new|new|the|a|an|der|die|das|den)\s+", "", s,
               flags=re.IGNORECASE)
    # Strip a redundant brand prefix ("All-New Honda CR-V" -> "CR-V"),
    # keeping conventional sub-brand prefixes (see _KEEP_BRAND_PREFIX).
    for name in {brand, normalize_brand_name(brand)}:
        if name and name.lower() not in _KEEP_BRAND_PREFIX:
            stripped = re.sub(r"^" + re.escape(name) + r"[\s:–-]+", "",
                              s, flags=re.IGNORECASE)
            if stripped != s and stripped:
                s = stripped
                break
    s = re.split(r"\s+and\s+", s, flags=re.IGNORECASE)[0]  # "Silverado and GMC"
    if s.lower() in {"racing", "strategic", "bespoke strategic"}:
        return ""
    if re.match(r"\S+['’]s\s", s):
        return ""  # possessive-led fragment ("Geely's Lynk & Co" was
        # the model of an unnamed Lynk & Co, night crawl 2026-12-31)
    canonical = normalize_brand_name(brand)
    if canonical and canonical.lower() not in _KEEP_BRAND_PREFIX \
            and re.search(r"(?<![A-Za-z0-9])" + re.escape(canonical)
                          + r"(?![A-Za-z0-9])", s, re.IGNORECASE):
        return ""  # the brand itself is not the model ("Lynk & Co"
        # as model of a Lynk & Co entry; word boundaries keep codes
        # like MG4 for brand MG); keep-prefix sub-brands
        # (Denza Z, ORA 5) are exempt
    if _NATIVE_RE.search(s) and brand and \
            normalize_brand_name(brand).lower() in s.lower():
        return ""  # "东风Honda" is the JV name, not a model
    s = re.sub(r"\s+(?:electric\s+)?(?:suv|suvs)$", "", s,
               flags=re.IGNORECASE)
    s = re.sub(r"^([A-Z]+\d+)s$", r"\1", s)  # plural code: E5s -> E5
    words = s.split()
    if not words or len(words) > 4:
        return ""
    lowered = [w.lower().strip(".'-") for w in words]
    if any(w in _HEADLINE_WORDS for w in lowered):
        return ""
    if any(re.fullmatch(r"(?:19|20)\d\d", w) for w in words):
        return ""  # a year is not a model ("Novità 2027 ...", "Event 2026")
    native_chars = len(_NATIVE_RE.findall(s))
    if native_chars > 6 or (native_chars and len(s) > 12):
        return ""  # long native-script headline, no known alias
    if len(words) == 1 and words[0].islower() and not re.fullmatch(
            r"i\d|i[A-Z]\d?", words[0]):
        return ""  # bare lowercase word is prose, not a model (BMW i3 ok)
    if all(w in _NON_MODEL_WORDS for w in lowered):
        return ""
    if lowered[0] in _VERB_LEADERS:
        return ""  # verb-led headline fragment ("Confirms 5" after
        # the clause cut removed "Launches At ...", 2026-12-29)
    if len(words) > 1 and all(
            w in _NON_MODEL_WORDS or w in _GENERIC_DESCRIPTORS
            for w in lowered):
        return ""  # descriptor phrase, not a name ("electric city
        # car" for the VW ID. Up, 2026-12-29); a single descriptor word
        # can be a real model (Honda City), a phrase of them cannot.
    return s


def _brand_aliases(brand: str) -> list[str]:
    canonical = normalize_brand_name(brand)
    aliases = [brand, canonical]
    aliases += [a for a, canon in BRAND_ALIASES.items()
                if normalize_brand_name(canon) == canonical]
    return sorted({a for a in aliases if a}, key=len, reverse=True)


def _brand_word_model(text: str, brand: str) -> str:
    """Model word right after a brand mention: "Suzuki Fronx Terbaru ...",
    "Mahindra Beacon Electric SUV", "Honda CR-V", "Nissan Juke ...".
    One capitalised word (plus a second proper word / "GLE and GLS");
    descriptors, verbs, months and ALL-CAPS headline words stop it."""
    for alias in _brand_aliases(brand):
        if not alias.isascii():
            continue
        for m in re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(alias)
                             + r"(?![A-Za-z])\s+", text, re.IGNORECASE):
            words = text[m.end():].split()
            if not words:
                continue
            first = words[0].strip(",:;")
            if not re.fullmatch(r"[A-Z][A-Za-z0-9]*(?:-[A-Z0-9]+)?", first):
                continue
            if first.lower() in _NON_MODEL_WORDS \
                    or first.lower() in _HEADLINE_WORDS \
                    or first.lower() in _MONTH_WORDS:
                continue
            if first.isupper() and len(first) > 4:
                continue  # ALL-CAPS headline ("BLACK BADGE SPECTRE ...")
            if len(words) >= 3 and words[1].lower() == "and" \
                    and re.fullmatch(r"[A-Z]{2,4}", words[2].strip(",:;")):
                return _clean_model(
                    f"{first} and {words[2].strip(',:;')}", brand)
            second = words[1].strip(",:;") if len(words) > 1 else ""
            if re.fullmatch(r"[A-Z][a-z]{2,14}", second) \
                    and second.lower() not in _NON_MODEL_WORDS \
                    and second.lower() not in _HEADLINE_WORDS \
                    and second.lower() not in _MONTH_WORDS:
                return _clean_model(f"{first} {second}", brand)
            return _clean_model(first, brand)
    return ""


def _specific_model(text: str, brand: str) -> str:
    """Sub-brand / glued-code shapes generic patterns mangle:
    "BYD's Denza Z" -> Denza Z, "长城ORA 5混动版" -> ORA 5 HEV,
    "新宝马i3广州车展" -> i3. A model candidate before the sub-brand
    mention means another car is the subject, so no hijack."""
    for pattern, build in (
            (r"\bDenza\s+([A-Z]\d?|\d{1,3}|[A-Z][a-z]{2,12}(?:\s?\d)?)\b",
             lambda m: f"Denza {m.group(1)}"),
            (r"腾势\s*([A-Z]\d?|\d{1,3})\b",
             lambda m: f"Denza {m.group(1)}"),
            (r"(?<![A-Za-z0-9])ORA\s+(\d{1,2})\s*(混动版|插混版|HEV|PHEV)?",
             lambda m: "ORA " + m.group(1)
             + (" HEV" if m.group(2) in ("混动版", "HEV") else
                " PHEV" if m.group(2) in ("插混版", "PHEV") else "")),
            (r"欧拉\s*(\d{1,2})\s*(混动版|HEV)?",
             lambda m: "ORA " + m.group(1)
             + (" HEV" if m.group(2) else ""))):
        m = re.search(pattern, text)
        if m and not _model_candidates(text[:m.start()]):
            return _clean_model(build(m), brand)
    if normalize_brand_name(brand) == "BMW" or "宝马" in text:
        m = re.search(r"(?<![A-Za-z0-9])(i\d|i[A-Z]\d?)(?![A-Za-z0-9])",
                      text)
        if m:
            return m.group(1)
        series = re.search(r"(?<![\dA-Za-z])(\d)\s*系", text)
        if series:
            return f"{series.group(1)} Series"
    return ""


def model_from_title(title: str, brand: str, summary: str = "") -> str:
    """Extract a clean model name from a headline, or "" when the headline
    names no clean model (roundup, quoted slogan, generic announcement).
    Callers must not invent a model from the headline fragment."""
    t = normalize_arabic_script(re.sub(r"\s+", " ", title).strip())
    # Drop a "Brand: ... " / "Brand – ..." prefix segment.
    for sep in (":", " – ", " - ", " | "):
        if sep in t:
            head, rest = t.split(sep, 1)
            # Only a bare-brand head is a prefix segment ("BYD: World
            # premiere ..."); "Bentley Torcal: ..." / "Mahindra Scorpio
            # Lifestyler | ..." carry the model in the head.
            if head.strip().lower() in {a.lower()
                                        for a in _brand_aliases(brand)} \
                    and len(rest.strip()) > 3:
                t = rest.strip()
            break

    # Multi-model announcements ("3 new models: 7GT, 9X, 8X").
    multi = _multi_model(t) or _multi_model(summary, context=t)
    if multi and not _model_candidates(t):
        return multi[:40]

    # Roundups name no single model: "Novità 2027 Lancia, i nuovi modelli
    # in arrivo", "Nouveautés 2027 ...", "2027 novelties ...". (A specific
    # model before the roundup word, "Bentley Torcal: toutes les
    # nouveautés", is not anchored at the start and still extracts.)
    if re.match(r"(?:20\d\d\s+)?(?:novità|novita|nouveautés|nouveautes|"
                r"novedades|novelties|new models|nuovi modelli)\b",
                t, re.IGNORECASE):
        return ""

    # Known multi-word model names generic patterns truncate
    # ("Hyundai Santa Fe" -> "Santa", "Ranger Super Duty" -> "Ranger
    # Super", "Ford F-150" -> "150", "Ford Frontline" lost behind
    # "Ford Motor Company" prose; 2026-12-28).
    for known in ("Ranger Super Duty", "Santa Fe", "Land Cruiser",
                  "Grand Cherokee", "Range Rover", "F-150", "Frontline"):
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(known)
                     + r"(?![A-Za-z0-9])", t, re.IGNORECASE):
            return known

    specific = _specific_model(t, brand)
    if specific:
        return specific

    # "<Brand> <OldModel> Designer Has a New Supercar Coming": the
    # brand/model in the headline are attribution, the announced car
    # is the code named in the summary ("Ferrari Enzo Designer ..."
    # -> Kode28, 2026-12-29). Earliest strong code wins (later codes
    # are the designer's earlier cars, e.g. Kode57).
    if re.search(r"\bdesigner\b", t, re.IGNORECASE) and summary:
        codes = [(pos, _clean_model(cand, brand))
                 for score, pos, cand in _model_candidates(summary)
                 if score >= 85 and _clean_model(cand, brand)]
        if codes:
            return min(codes)[1][:40]

    # Best explicit model pattern in the title; candidates must clean,
    # and short tokens near the brand mention are preferred.
    brand_ends = [m.end() for alias in _brand_aliases(brand)
                  for m in re.finditer(re.escape(alias), t, re.IGNORECASE)]
    candidates = []
    for score, pos, cand in _model_candidates(t):
        cleaned = _clean_model(cand, brand)
        if not cleaned:
            continue
        if any(0 <= pos - end <= 30 for end in brand_ends):
            score += 15  # right after the brand: almost surely the car
        candidates.append((score, pos, cleaned))
    if candidates:
        # A candidate right after "launch for / unveils / reveals" etc. is
        # almost certainly the announced car, even if another code appears.
        for m in re.finditer(r"(?:launch for|unveils?|reveals?|debut of|"
                             r"premiere of|enthüllt|stellt)\s+(?:the\s+|den\s+|die\s+|das\s+)?",
                             t, re.IGNORECASE):
            after = [c for c in candidates if m.end() - 1 <= c[1] <= m.end() + 60]
            if after:
                # Earliest strong candidate after the verb: descriptors
                # may precede it, but a later code usually belongs to a
                # subordinate clause ("launch for 2027 001, following
                # Nio's ET5T" -> 001, not ET5T).
                strong = [c for c in after if c[0] >= 80] or after
                return min(strong, key=lambda c: c[1])[2][:40]
        return max(candidates, key=lambda c: (c[0], -c[1]))[2][:40]

    # Known native-script model alias (神行者8, GRセリカ, レヴエルト SV).
    native = _native_alias_model(t)
    if native:
        return native

    # Capitalised model word right after the brand (Fronx, Beacon, CR-V).
    brand_word = _brand_word_model(t, brand)
    if brand_word:
        return brand_word

    # Quoted model name in a CJK headline (『...』/「...」), cleaned: a
    # quoted slogan (Korean "...다 비켜라"... headlines) does not pass.
    quoted = re.search(r"[『「]([^』」]{2,24})[』」]", t)
    if quoted and _NATIVE_RE.search(t):
        cleaned = _native_alias_model(quoted.group(1)) \
            or _clean_model(quoted.group(1), brand)
        if cleaned:
            return cleaned

    # "... unveils the new Skyline": named model after the unveil verb.
    m = re.search(r"(?:unveils?|reveals?|debut of|premiere of)\s+"
                  r"(?:the\s+)?(?:new\s+)?([A-Z][a-zA-Z-]{2,14})\b", t)
    if m:
        cleaned = _clean_model(m.group(1), brand)
        if cleaned:
            return cleaned

    # Fallback: strip brand/alias + leading verbs, cut the clause, then
    # validate. Whatever does not clean is a headline fragment -> "".
    s = t
    for alias in _brand_aliases(brand):
        s = re.sub(r"^" + re.escape(alias) + r"\b[\s:–-]*", "", s,
                   flags=re.IGNORECASE)
    s = re.sub(r"^(?:unveils?|reveals?|launches?|says?|ships? first|"
               r"presses ahead with|enthüllt|stellt vor|präsentiert)\s+",
               "", s, flags=re.IGNORECASE)
    s = _CLAUSE_CUT.sub("", s).strip(" ,:–-")
    if _NATIVE_RE.search(s):
        for alias in _brand_aliases(brand):
            if s.startswith(alias):
                s = s[len(alias):].lstrip(" :：・")
                break
        s = re.split(r"[、。・:：|｜]|正式|开启|将于|亮相|上市|发布|発売|登場|출시|공개",
                     s)[0].strip()
    cleaned = _clean_model(s, brand)
    if cleaned or not summary:
        return cleaned
    lead = re.sub(r"\s+", " ", summary)[:240]
    m = re.search(r"[Ww]ith the ([A-Z][a-zA-Z-]{2,14})\b", lead)
    if m:
        return _clean_model(m.group(1), brand)
    return (_specific_model(lead, brand) or _native_alias_model(lead)
            or _brand_word_model(lead, brand) or "")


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
    "سيارة اختبارية", "نموذج اختباري", "خودروی مفهومی", "کانسپت",
    "conceptauto", "samochód koncepcyjny", "konsept otomobil", "xe ý tưởng",
    "mobil konsep", "รถต้นแบบ",
]
_WORLD_PREMIERE_TERMS = [
    "world premiere", "world-premiere", "global debut", "global premiere",
    "world debut", "weltpremiere", "weltdebüt", "première mondiale",
    "estreno mundial", "anteprima mondiale", "estreia mundial",
    "wereldpremière", "światowa premiera", "dünya prömiyeri",
    "世界首发", "全球首发", "全球首秀", "世界初公開", "세계 최초 공개",
    "الظهور العالمي الأول", "التدشين العالمي", "رونمایی جهانی",
    "월드 프리미어", "ra mắt toàn cầu", "debut global", "เปิดตัวระดับโลก",
]
# (aliases, code, label) — aliases matched case-insensitively.
_MARKETS = [
    (["south korea", "korea", "korean", "한국", "대한민국"], "KR", "South Korea"),
    (["australia", "australian", "australien", "aussie"], "AU", "Australia"),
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
    (["brazil", "brazilian", "brasilien", "brasil"], "BR", "Brazil"),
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
    (["south africa", "south african", "südafrika"], "ZA", "South Africa"),
    (["saudi arabia", "السعودية", "المملكة العربية السعودية"],
     "SA", "Saudi Arabia"),
    (["qatar", "قطر"], "QA", "Qatar"),
    (["kuwait", "الكويت"], "KW", "Kuwait"),
    (["oman", "عمان", "سلطنة عمان"], "OM", "Oman"),
    (["bahrain", "البحرين"], "BH", "Bahrain"),
    (["egypt", "مصر"], "EG", "Egypt"),
    (["morocco", "المغرب"], "MA", "Morocco"),
    (["iran", "إيران", "ایران"], "IR", "Iran"),
    (["iraq", "العراق"], "IQ", "Iraq"),
    (["jordan", "الأردن"], "JO", "Jordan"),
    (["lebanon", "لبنان"], "LB", "Lebanon"),
    (["الخليج", "الشرق الأوسط"], "ME", "Middle East"),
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
    "arrives in", "arriving in", "arrive in", "on sale", "market", "ships to",
    "bringing", "heading to", "bound for", "approved for", "approval for", "출시",
    "上市", "発売", "初公開", "ra mắt", "meluncur", "diluncurkan",
    "peluncuran", "เปิดตัว", "tanıtım", "introductie", "wprowadzenie",
    "llega a", "chega a", "introduction in",
    "إطلاق", "تطلق", "يطلق", "تدشين", "تدشن", "طرح", "عرضه",
    "رونمایی", "معرفی",
]


def classify_release(title: str, summary: str = "",
                     source_country: str | None = None) -> tuple[str | None, dict | None]:
    """(releaseKind, market) for a feed item; (None, None) when unclear.

    Priority: explicit showcar/concept > world premiere > market premiere.
    A market needs a launch-ish word near the market name, so a passing
    country mention ("lawsuit in Australia blocks the launch" far away,
    brand home country in a dateline) does not invent a market premiere.
    """
    text = normalize_arabic_script(f"{title}. {summary}")
    low = text.lower()
    if _contains_any(low, _SHOWCAR_TERMS):
        return "showcar", None
    if _contains_any(low, _WORLD_PREMIERE_TERMS):
        return "world_premiere", None
    # China JV compound （一汽-大众 / FAW-VW / GAC Toyota ...): the car is
    # built and sold in China by construction, so the launch is a CN
    # market premiere even when the headline never says "China".
    if any(alias in title.lower() for alias in _JV_COMPOUND_ALIASES):
        return "market_premiere", {"code": "CN", "label": "China"}
    # "Domestic launch" in a Korean outlet = South Korea market, etc.
    if "국내" in text and "출시" in text and source_country in _COUNTRY_MARKET:
        code, label = _COUNTRY_MARKET[source_country]
        return "market_premiere", {"code": code, "label": label}
    best = None  # (distance launch<->market, code, label)
    for aliases, code, label in _MARKETS:
        for alias in aliases:
            alias = normalize_arabic_script(alias)
            for m in re.finditer(re.escape(alias), low):
                if alias[0].isascii() and (
                        (m.start() > 0 and (low[m.start() - 1].isalnum()))
                        or (m.end() < len(low) and low[m.end()].isalpha())):
                    continue  # part of a longer word, not the market name
                # Real gap between launch term and market name; the
                # alias length breaks ties towards the specific market
                # ("South Africa" over the "Africa" inside it).
                gaps = []
                for t in _LAUNCH_NEAR:
                    term = normalize_arabic_script(t)
                    for tm in re.finditer(re.escape(term), low):
                        gap = max(tm.start() - m.end(),
                                  m.start() - tm.end(), 0)
                        if gap <= 70:
                            gaps.append(gap)
                if gaps:
                    score = min(gaps) - len(alias)
                    if best is None or score < best[0]:
                        best = (score, code, label)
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
    # AR / FA deliveries
    "بدء التسليم", "تسليم العملاء", "آغاز تحویل", "تحویل به مشتریان",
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
    "mở bán", "发布", "推出", "diluncurkan", "peluncuran", "meluncur", "mulai dijual",
    "วางจำหน่าย", "เปิดขาย",
    # AR / FA market launch
    "إطلاق", "بدء البيع", "طرح في الأسواق", "آغاز فروش", "پیش فروش",
    "به بازار آمد", "عرضه به بازار",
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
    # AR / FA unveiling
    "تدشين", "الكشف عن", "الظهور الأول", "رونمایی", "پرده برداری",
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


# --- Confidence score + quarantine tiers (Timo 2026-12-31) -----------------
# Check first, then live (docs/ROBUSTNESS.md): every NEW crawl entry is
# scored 0-100 from deterministic semantic signals. Official sources
# (oem/social registry entries, confidence "confirmed") bypass
# quarantine; proven non-vehicles are hard-rejected by
# rejection_reason() before scoring ever matters. Everything else
# below QUARANTINE_PUBLISH_SCORE waits in data/quarantine.json (not in
# the app) until a second source confirms it or the daily check
# promotes it (backend/promote_quarantine.py). Score alone never
# deletes: even a very low score is quarantined for a human/agent
# verdict, so recall is preserved while junk stays out of the app.
# Entries already live when this shipped are grandfathered: merge()
# never re-scores or demotes existing releases.
QUARANTINE_PUBLISH_SCORE = 70
QUARANTINE_LOW_SCORE = 40

# Model strings that are headline fragments, not cars ("Geely EVs Have
# Arrived", "Kia Debuting", "Mercedes Confirms 5", "Genesis Is Already",
# "Maruti Suzuki Hybrid", "Tesla FSD" -- Timo's 2026-12-30/31 finds).
# A model made only of generic words, or containing a headline verb,
# is scored down hard; it can still be promoted after a check if a
# real car hides behind it (Honda "City" is one generic word, hence
# quarantine, not rejection).
_GENERIC_MODEL_WORDS = {
    "electric", "city", "car", "cars", "suv", "suvs", "hybrid",
    "concept", "model", "models", "new", "next", "flagship", "sedan",
    "hatchback", "crossover", "mpv", "pickup", "wagon", "coupe",
    "coupé", "ev", "evs", "bev", "phev", "hev", "vehicle", "vehicles",
}
_HEADLINE_VERB_WORDS = {
    "debuting", "debuts", "arrived", "arrives", "confirms",
    "confirmed", "already", "have", "has", "is", "will", "coming",
    "launches", "launching", "unveils", "unveiling", "reveals",
    "revealed", "teased", "spied", "gets", "goes", "set",
}
_SOFTWARE_MODEL_WORDS = {
    "fsd", "autopilot", "ota", "software", "infotainment",
}


def _model_is_generic(model: str) -> bool:
    words = [w for w in re.split(r"[^A-Za-zÀ-ÿ0-9]+", (model or "").lower())
             if w]
    if not words:
        return True
    if any(w in _HEADLINE_VERB_WORDS or w in _SOFTWARE_MODEL_WORDS
           for w in words):
        return True
    return all(w in _GENERIC_MODEL_WORDS for w in words)


def _text_contains(text_low: str, needle: str) -> bool:
    needle = (needle or "").strip().lower()
    if not needle:
        return False
    if needle.isascii() and re.search(r"[a-z0-9]", needle):
        return re.search(r"(?<![a-z0-9])" + re.escape(needle)
                         + r"(?![a-z0-9])", text_low) is not None
    return needle in text_low



def _model_squashed_in(text_low: str, model: str) -> bool:
    """Spacing/punctuation-insensitive model match: "Ti7" in a
    headline that writes "Ti 7", "ID.Up" vs "ID Up"."""
    squashed_model = re.sub(r"[^a-z0-9]", "", (model or "").lower())
    if len(squashed_model) < 3:
        return False
    return squashed_model in re.sub(r"[^a-z0-9]", "", text_low)

# Existing-model news (2027-01-01 evening audit): equipment/colour/
# promo items about cars already on sale (Onvo ES6 misattributed,
# Onvo L60, Xiaomi SU7) all scored exactly 70 and published, because
# model+brand+date+specs alone reach the threshold and the article-
# type penalties above do not cover this class. A title that only
# announces a new colour, an equipment/configuration upgrade, a new
# trim line or a price cut for an existing model is not a release.
# -30 (not -40 like stats/promo): the 70-point false hits land at
# 40, i.e. quarantined but still at QUARANTINE_LOW_SCORE, so a
# genuine release caught by this guard stays second-source
# promotable instead of dropping into the low tier that may not
# confirm itself (2027-01-02 guard). Quarantine delays, never
# deletes, so recall is preserved either way.
_EXISTING_MODEL_NEWS_TERMS = [
    # New colour / paint (EN/DE/ZH)
    "new color", "new colour", "new exterior color",
    "new exterior colour", "new paint", "additional color",
    "additional colour", "neue farbe", "neue lackierung",
    "neue außenfarbe", "neue farboption", "zusätzliche farbe",
    "新增配色", "新配色", "新增车色", "新车色", "全新车色",
    "新增颜色", "新颜色", "新增外观颜色",
    # Equipment / configuration upgrade without a model change
    "equipment upgrade", "equipment update", "configuration upgrade",
    "configuration update", "upgraded equipment",
    "more standard equipment", "adds standard equipment",
    "new equipment", "ausstattungs-upgrade", "ausstattungsupgrade",
    "ausstattungs-update", "ausstattungsupdate", "mehr ausstattung",
    "neue ausstattung", "配置升级", "配置更新", "新增配置",
    "配置调整", "增配",
    # New trim / equipment line without a launch. ZH 新增车型/
    # 新增版本 is the standard "a variant joins the lineup" wording,
    # distinct from 全新车型 (a genuinely new model, see below).
    "new trim", "new trim level", "new entry-level trim",
    "new base trim", "neue ausstattungslinie",
    "neue ausstattungsvariante", "新增车型", "新增版本", "新增款型",
    # Price cut on an existing model ("discount"/购车权益 purchase
    # promos are already penalised separately in score_new_entry)
    "price cut", "prices cut", "price reduction", "price drop",
    "price slashed", "preissenkung", "preisreduzierung",
    "preis gesenkt", "wird günstiger", "降价", "直降", "官降",
    "价格下调", "售价下调",
]
# Strong launch signals that exempt a title from the penalty above:
# a genuine premiere that happens to mention a colour/trim/price
# must not be held back. Reuses _WORLD_PREMIERE_TERMS,
# _SHOWCAR_TERMS, _NEW_MODEL_TERMS and the facelift terms from
# _DERIVATIVE_TERMS (facelifts/new generations are legitimate
# entries). Deliberately NOT the full _PREMIERE_TERMS/_LAUNCH_TERMS:
# vorgestellt/präsentiert/presentation and bare launch/on sale/上市
# routinely attach to the trim or colour itself ("新增车型上市",
# "new trim goes on sale"), so they must not exempt. Only the core
# premiere words plus new-model/new-generation phrasing do; ZH 上市
# exempts only as 新车上市/全新上市 (a new car going on sale), and
# bare 全新 never exempts ("全新车色" is a colour, not a car).
_STRONG_LAUNCH_TERMS = [
    "premiere", "debut", "unveil", "unveiling", "weltpremiere",
    "debüt", "enthüllt", "enthüllung",
    "new generation", "next generation", "next-generation",
    "neue generation", "nächste generation",
    "首发", "首秀", "新车上市", "新车发布", "全新上市",
    "全新一代", "新一代", "新型",
]


def _has_strong_launch_signal(title: str, title_low: str,
                              brand: str, model: str) -> bool:
    """True when the title itself announces a premiere / new model /
    facelift / new generation (see _STRONG_LAUNCH_TERMS comment).
    _NEW_MODEL_TERMS and _DERIVATIVE_TERMS are defined below
    score_new_entry; they are resolved at call time."""
    facelift_terms = dict(_DERIVATIVE_TERMS)["facelift"]
    if _contains_any(title_low, _WORLD_PREMIERE_TERMS + _SHOWCAR_TERMS
                     + _NEW_MODEL_TERMS + facelift_terms
                     + _STRONG_LAUNCH_TERMS):
        return True
    # "all-new <brand/model>" is a new-model claim, but the existing
    # _NEW_MODEL_TITLE_RE also matches "all-new colour", so require
    # the brand or model right after "all-new" here. Same for ZH
    # 全新<brand/model> ("全新小米SU7"), never bare 全新.
    for name in (brand, model):
        if name and re.search(r"\ball[- ]new\s+" + re.escape(name),
                              title, re.IGNORECASE):
            return True
        if name and re.search(r"全新\s*" + re.escape(name), title,
                              re.IGNORECASE):
            return True
    return False


def score_new_entry(entry: dict, title: str = "", summary: str = "",
                    source_type: str | None = None,
                    official: bool = False, published=None
                    ) -> tuple[int, list[str]]:
    """Semantic confidence score (0-100) + reasons for a NEW entry.

    Signals (docs/ROBUSTNESS.md): model verbatim in title/summary,
    brand as subject, official source, explicit date, known release
    kind/show, stated specs; penalties for generic/verb-phrase
    models, unnamed models, rumour wording, TBA dates, a release
    date that is just the article date, and single weak (news)
    sources. Deterministic, no LLM."""
    if not title and not summary:
        original = (entry.get("description") or {}).get("original", "")
        title, _, summary = original.partition(". ")
    title_low, summary_low = title.lower(), summary.lower()
    score, reasons = 40, ["base:40"]
    model = (entry.get("model") or "").strip()
    if official or source_type in ("oem", "social"):
        score += 30
        reasons.append("official-source:+30")
    elif source_type == "news":
        score -= 5
        reasons.append("single-news-source:-5")
    if model.lower() == "unknown model":
        score -= 20
        reasons.append("unnamed-model:-20")
    elif _model_is_generic(model):
        score -= 30
        reasons.append("generic-or-verb-model:-30")
    elif _text_contains(title_low, model) or _model_squashed_in(
            title_low, model):
        score += 20
        reasons.append("model-in-title:+20")
    elif _text_contains(summary_low, model) or _model_squashed_in(
            summary_low, model):
        score += 10
        reasons.append("model-in-summary:+10")
    elif len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
                        r"\u0400-\u04ff\u0600-\u06ff\u0e00-\u0e7f]",
                        title + summary)) >= 10:
        # Non-Latin source (パジェロ, 海鲸, 猛禽): the Latin model name
        # is a transliteration of a name the article does state, so
        # verbatim matching must not penalise exactly the global
        # coverage Car Radar exists for.
        score += 10
        reasons.append("model-native-script:+10")
    else:
        # Editorial/transliterated name not verbatim in a Latin
        # source: check before publishing.
        score -= 10
        reasons.append("model-not-verbatim:-10")
    brand_names = _brand_aliases(entry.get("brand") or "")
    parent = _SUB_BRAND_PARENTS.get(entry.get("brand") or "")
    if parent:
        brand_names += [parent] if isinstance(parent, str) \
            else list(parent)
    if any(_text_contains(title_low, b) for b in brand_names):
        score += 10
        reasons.append("brand-in-title:+10")
    elif any(_text_contains(summary_low[:300], b) for b in brand_names):
        score += 5
        reasons.append("brand-in-summary-lead:+5")
    else:
        score -= 10
        reasons.append("brand-not-prominent:-10")
    confidence = entry.get("confidence")
    if confidence == "confirmed":
        score += 5
        reasons.append("confidence-confirmed:+5")
    elif confidence == "rumour":
        score -= 10
        reasons.append("rumour-wording:-10")
    release = entry.get("releaseDate") or {}
    precision = release.get("precision")
    if precision in ("day", "month"):
        score += 10
        reasons.append("explicit-date:+10")
    elif precision in ("quarter", "season", "part_of_year"):
        score += 5
        reasons.append("period-date:+5")
    elif precision == "tba":
        score -= 10
        reasons.append("date-tba:-10")
    if published is not None and precision == "day" \
            and release.get("start") == published.isoformat() \
            and not official:
        # A "release" on the article's own day from a news source is
        # usually the announcement/deadline date, not a launch.
        score -= 10
        reasons.append("date-equals-article-date:-10")
    if entry.get("releaseKind") in ("world_premiere",
                                    "market_premiere", "showcar"):
        score += 5
        reasons.append("release-kind-known:+5")
    if entry.get("eventName"):
        score += 5
        reasons.append("auto-show-anchored:+5")
    if entry.get("details"):
        score += 5
        reasons.append("specs-stated:+5")
    if "/" in model:
        score -= 5
        reasons.append("multi-model-headline:-5")
    # 2027-01-01 audit: all 8 new published entries scored 70-90 yet
    # none was a launch -- sales/delivery statistics, purchase
    # benefits, an AI game and listicles score high on model+brand+
    # date+specs alone. Penalise the article TYPE, not just the model
    # string; a genuine launch hiding in such an article is delayed
    # to quarantine, never deleted.
    if re.fullmatch(r"\d[\d,]*\s*(units?|ps|hp|万辆|辆|万台|台)?",
                    model.lower()):
        score -= 30
        reasons.append("numeric-fragment-model:-30")
    # 2027-01-02 evening audit: DE/ZH stats titles slipped through
    # ("Tesla Q4 2026: Rekord mit rund 511.000 Auslieferungen" 70,
    # Chery "300万辆、125万辆、210万辆！…三个突破" 80) because the
    # stats terms were EN/ZH-销量 only. 万辆 in a title is a units
    # count, never a launch.
    if _contains_any(title_low, (
            "sales", "deliveries", "delivered", "sold", "units",
            "auslieferungen", "auslieferung", "verkaufszahlen",
            "absatzzahlen", "absatzrekord", "zulassungszahlen",
            "verkaufsstatistik", "交付", "销量", "售出", "卖出",
            "成绩单", "销冠", "万辆")):
        score -= 40
        reasons.append("sales-or-delivery-stats:-40")
    # Non-car appliances from multi-category makers (Xiaomi rice
    # cooker quarantined 2027-01-02, air-conditioner before it).
    if _contains_any(title_low, (
            "rice cooker", "电饭煲", "空调", "洗衣机", "冰箱",
            "air conditioner", "washing machine")):
        score -= 40
        reasons.append("non-car-appliance:-40")
    if _contains_any(title_low, (
            "购车权益", "首付", "0息", "purchase benefits",
            "buying benefits", "discount", "rabattaktion")):
        score -= 40
        reasons.append("purchase-promo:-40")
    if _contains_any(title_low, (
            "grok", "ai model", "language model", "大模型",
            "游戏", "racing game", "video game")):
        score -= 40
        reasons.append("ai-or-game:-40")
    if _contains_any(title_low, (
            "worth waiting", "cars worth", "注目新型車", "5選",
            "top 5", "top 10", "best cars", "upcoming cars in")):
        score -= 30
        reasons.append("list-article:-30")
    # Existing-model news (see _EXISTING_MODEL_NEWS_TERMS): colour/
    # equipment/trim/price items about a car already on sale, unless
    # the title also carries a strong launch signal.
    if _contains_any(title_low, _EXISTING_MODEL_NEWS_TERMS) \
            and not _has_strong_launch_signal(
                title, title_low, entry.get("brand") or "", model):
        score -= 30
        reasons.append("existing-model-news:-30")
    return max(0, min(100, score)), reasons


# --- Variant kind (new model vs derivative of an existing model) -------------
# Timo 2026-12-26: special derivatives of already-released cars (police
# version, "L" long-wheelbase, performance/sport versions, special
# editions, facelifts, body variants) must be marked as derivatives, not
# presented like brand-new models. Conservative: a derivative type needs
# an explicit variant signal in the text (or an unambiguous model suffix
# like "Model Y L" with long/six-seat wording); "new_model" needs explicit
# all-new/new-model wording. Everything else stays (None, None).
_DERIVATIVE_TERMS = [
    ("police", [
        "police vehicle", "police version", "police suv", "police car",
        "patrol vehicle", "patrol car", "polizeifahrzeug", "polizeiversion",
        "polizeiauto", "streifenwagen", "警车", "警察版", "パトカー",
        "경찰차", "vehículo policial", "version police", "versione polizia",
        "viatura policial", "politievoertuig", "radiowóz", "polis aracı",
        "xe cảnh sát", "mobil polisi", "รถตำรวจ",
    ]),
    ("special_vehicle", [
        "armored version", "armoured version", "armored vehicle",
        "armoured vehicle", "gepanzerte version", "sonderfahrzeug",
        "taxi version", "taxiversion", "camper version", "campervan version",
        "camping version", "ambulance version", "rettungswagen-version",
        "fire brigade vehicle", "feuerwehrfahrzeug", "防弹版", "出租车版",
        "救护车版", "방탄", "택시 버전",
    ]),
    ("long_wheelbase", [
        "long-wheelbase", "long wheelbase", "langversion", "verlängerte version",
        "langer radstand", "加长版", "加长型", "长轴距", "ロングホイールベース",
        "롱휠베이스", "versión larga", "version longue", "versione lunga",
        "versão longa", "verlengde versie", "wersja przedłużona",
        "uzun dingil", "bản trục cơ sở dài", "versi sumbu roda panjang",
    ]),
    ("facelift", [
        "facelift", "face-lift", "modellpflege", "model refresh",
        "mid-cycle refresh", "mid-life update", "改款", "中期改款",
        "マイナーチェンジ", "페이스리프트", "restyling", "rediseño",
        "restylage", "reestilização", "opfrisbeurt", "lifting modelu",
        "makyaj", "nâng cấp giữa vòng đời",
    ]),
    ("special_edition", [
        "special edition", "limited edition", "sondermodell", "sonderedition",
        "limitierte edition", "limitiertes sondermodell", "jubiläumsmodell",
        "anniversary edition", "特别版", "限量版", "記念モデル", "特別仕様車",
        "스페셜 에디션", "한정판", "edición especial", "édition spéciale",
        "edizione speciale", "edição especial", "speciale editie",
        "edycja specjalna", "özel seri", "bản đặc biệt", "edisi khusus",
        "รุ่นพิเศษ",
    ]),
    ("performance", [
        "performance version", "performance line", "performance model",
        "high-performance version", "sport version", "sports version",
        "sportversion", "leistungsversion", "performance-version",
        "性能版", "高性能版", "スポーツバージョン", "고성능 버전",
        "versión deportiva", "version sportive", "versione sportiva",
        "versão esportiva", "sportversie", "wersja sportowa",
        "performans versiyonu", "bản thể thao", "versi performa",
    ]),
    ("body_variant", [
        "wagon version", "estate version", "kombi-version", "kombiversion",
        "convertible version", "cabriolet version", "cabrio-version",
        "roadster version", "shooting brake version", "hatchback version",
        "coupe version", "coupé version", "敞篷版", "旅行版", "轿跑版",
        "ワゴン版", "オープン版", "왜건 버전", "컨버터블 버전",
        "versión familiar", "versión descapotable", "version break",
        "version cabriolet", "versione wagon", "versione cabrio",
        "versão perua", "versão conversível", "stationwagenversie",
        "wersja kombi", "wersja kabriolet",
    ]),
]
# Performance sub-brand badges: only a derivative signal when the text
# frames it as a version/line of an existing model (a model simply named
# "GT" or a standalone AMG model is not marked).
_PERFORMANCE_BADGE_RE = re.compile(
    r"\b(?:AMG|RS|GTI|GT|Nismo|Type R|M Performance)\b[^.]{0,60}"
    r"\b(?:version|variant|line|derivative|ableger)\b"
    r"|\b(?:version|variant|derivative|ableger)\b[^.]{0,60}"
    r"\b(?:AMG|RS|GTI|GT|Nismo|Type R|M Performance)\b",
    re.IGNORECASE)
_NEW_MODEL_TERMS = [
    "all-new model", "brand-new model", "completely new model",
    "entirely new model", "new model series", "new nameplate",
    "komplett neues modell", "völlig neues modell", "neue modellreihe",
    "全新车型", "全新车系", "新型車", "신형 모델", "완전히 새로운 모델",
    "modelo completamente nuevo", "nouveau modèle", "modello tutto nuovo",
    "modelo totalmente novo", "volledig nieuw model", "zupełnie nowy model",
    "tamamen yeni model", "mẫu xe hoàn toàn mới", "model yang benar-benar baru",
]
# "all-new <Model>" in a title is a new generation/model claim; keep it
# title-only so summary boilerplate ("all-new interior") does not count.
_NEW_MODEL_TITLE_RE = re.compile(
    r"\ball[- ]new\s+[A-Z0-9]", re.IGNORECASE)


def classify_variant(title: str, summary: str = "",
                     model: str = "") -> tuple[str | None, str | None]:
    """(variantKind, derivativeType): "derivative"+type, "new_model"+None,
    or (None, None) when the text does not say. See section comment."""
    text = f"{title}. {summary}"
    low = text.lower()
    for dtype, terms in _DERIVATIVE_TERMS:
        if _contains_any(low, terms):
            return "derivative", dtype
    if _PERFORMANCE_BADGE_RE.search(text):
        return "derivative", "performance"
    # Alpina models are performance derivatives of BMW models by
    # definition (B7 <- 7 Series, XB7 <- X7), even when BMW markets the
    # brand as standalone (Timo 2026-12-26).
    if re.search(r"\balpina\b", low):
        return "derivative", "performance"
    # Independent tuner / official performance sub-brand cars are
    # performance derivatives of a base OEM model by definition, never
    # a new model of the OEM (Brabus 800, TechArt GTstreet, ...).
    if _special_brand(text):
        return "derivative", "performance"
    # "Model Y L"-style suffix: trailing standalone L + long/six-seat
    # wording in the text (the L alone could be a trim letter).
    if re.search(r"\sL$", (model or "").strip()) and _contains_any(low, [
            "long", "six-seat", "six seat", "6-seat", "6 seat",
            "sechs sitze", "sechs-sitz", "加长", "六座"]):
        return "derivative", "long_wheelbase"
    if _contains_any(low, _NEW_MODEL_TERMS) \
            or _NEW_MODEL_TITLE_RE.search(title):
        return "new_model", None
    return None, None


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
    # CNG (compressed natural gas, Timo 2026-12-31 Renault Triber Turbo
    # CNG): bi-fuel petrol engines, but CNG is the distinguishing fuel.
    ("CNG", [r"(?<![A-Za-z])CNG(?![A-Za-z0-9])", r"\bnatural gas\b",
             r"\bErdgas\b", r"\bgas natural\b", r"\bgaz naturel\b"]),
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
    if "CNG" in found and "ICE" in found:
        # A CNG variant's petrol mention is the same bi-fuel engine
        # (Triber Turbo CNG), not a separate petrol drivetrain.
        found.remove("ICE")
    order = ["BEV", "PHEV", "REEV", "HEV", "FCEV", "CNG", "ICE"]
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


_CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "CNY", "元": "CNY", "円": "JPY",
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
            candidates.append((priority, m.start(), value, currency, m))
    # CJK range without a leading symbol: 售价约25万-30万元 — register
    # the low end so the range logic below can attach amountMax.
    for m in re.finditer(rf"(?<![\d.,]){amount}\s*(?:[-–—~])\s*{amount}\s*(元|円)",
                         text, re.I):
        value = _parse_number(m.group(1))
        if value is None:
            continue
        if m.group(2):
            value *= 10000
        if m.group(3):
            value *= 1000
        if 1000 <= value <= 10_000_000:
            # Match object spans the whole range; emulate low-end match
            # by storing position and letting tail scan start after the
            # low amount via a trimmed pseudo-match below.
            candidates.append((0, m.start(), value,
                               "JPY" if m.group(7) == "円" else "CNY", m))
    # Japanese yen written with the kanji (e.g. 450万円): the 万 in the
    # amount group already scaled the value above via the 元 pattern
    # shape, so handle 円 explicitly here.
    for m in re.finditer(rf"(?<![\d.,]){amount}\s*円", text, re.I):
        value = _parse_number(m.group(1))
        if value is None:
            continue
        if m.group(2):
            value *= 10000
        if m.group(3):
            value *= 1000
        if 1000 <= value <= 10_000_000:
            candidates.append((2, m.start(), value, "JPY", m))
    if not candidates:
        return None
    _prio, _pos, value, currency, match = min(candidates, key=lambda c: (c[0], c[1]))
    if abs(value - round(value)) < 0.01:
        value = int(round(value))
    price = {"amount": value, "currency": currency}
    before = text[max(0, match.start() - 40):match.start()].lower()
    if re.search(r"(approx|approximately|around|about|roughly|estimated|"
                 r"expected|ca\.|circa|ungefähr|etwa|rund|~|≈|约|およそ|約)[.\s]*$",
                 before) or "~" in text[max(0, match.start() - 12):match.start()]:
        price["approx"] = True
    if currency == "CNY" and re.search(r"\bJPY\b|円|\byen\b",
                                       text[match.start():match.end() + 20], re.I):
        currency = price["currency"] = "JPY"
    # Range: "€40,000–€45,000", "$40k to $45k", "25万-30万元".
    if len(match.groups()) >= 7 and match.group(4):
        high = _parse_number(match.group(4))
        if high is not None:
            if match.group(5):
                high *= 10000
            if match.group(6):
                high *= 1000
            if value < high <= 10_000_000:
                price["amountMax"] = int(round(high))
    tail = text[match.end():match.end() + 40]
    range_match = re.match(
        rf"\s*(?:[-–—~]|to|bis)\s*(?:\$|€|£|¥)?\s*{amount}\s*"
        rf"(USD|EUR|GBP|CNY|RMB|JPY|Euro|Dollar|元|円)?", tail, re.I)
    if range_match:
        high = _parse_number(range_match.group(1))
        if high is not None:
            if range_match.group(2):
                high *= 10000
            if range_match.group(3):
                high *= 1000
            if value < high <= 10_000_000:
                price["amountMax"] = int(round(high)) if abs(high - round(high)) < 0.01 else high
    return price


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


# --- Announced-but-undated entries (precision "tba") -------------------------
# Diagnosis 2026-12-26: the explicit-future-date gate was the single
# biggest loss (93 release-like brand items with no parseable date vs 14
# passing). Many real announcements are pre-sales/teasers/official-image
# reveals whose date sits in the article body or is not announced yet.
# Such items become "announced, date TBA" entries when they are clearly
# future-facing and recent; past-tense launch-day news ("launched today")
# stays out — this is an upcoming-releases radar. TBA entries sort after
# dated ones in the UI and never appear in calendar cells/period lists.
_TBA_FUTURE_TERMS = [
    "pre-sale", "presale", "pre-order", "preorder", "pre-orders open",
    "orders open", "order books open", "ahead of launch", "ahead of its launch",
    "ahead of the launch", "before launch", "before its launch",
    "official images", "teaser", "teased", "teases", "coming soon",
    "will launch", "will debut", "to debut", "set to launch",
    "set to debut", "expected to launch", "expected to debut",
    "launch expected", "debut expected", "spied ahead", "spotted ahead",
    "camouflaged", "prototype spotted", "first look",
    "vorverkauf", "vorbestell", "teaser", "erlkönig", "vor dem marktstart",
    "prévente", "preventa", "prevendita", "pré-venda", "voorverkoop",
    "przedsprzedaż", "ön satış", "đặt trước", "pemesanan awal",
    "预售", "开启预售", "即将上市", "即将发布", "即将亮相", "官图",
    "实车曝光", "谍照", "预告", "先行",
    "発売予定", "登場予定", "先行公開", "ティーザー",
    "출시 예정", "공개 예정", "사전계약", "사전예약", "티저",
    "sắp ra mắt", "segera meluncur", "เร็วๆ นี้",
    "готовится к премьере", "скоро появится", "kommer snart",
    "připravuje se", "în curând", "σύντομα",
]
_TBA_PAST_TERMS = [
    "launched today", "launched yesterday", "has launched", "have launched",
    "has been launched", " launched from",
    "now on sale", "goes on sale today", "unveiled today", "debuted today",
    "officially launched", "正式上市", "今日上市", "오늘 출시", "正式发布",
    "本日発売", "heute vorgestellt", "jetzt erhältlich", "ab sofort erhältlich",
    "上市20天", "售空", "已上市", "正式开启交付", "已经上市",
    "lanzamiento oficial", "así vivimos la llegada",
]
TBA_MAX_AGE_DAYS = 60


def parse_published(raw: str | None):
    """Feed pubDate (RFC 822 / ISO 8601) -> date, or None."""
    if not raw:
        return None
    raw = raw.strip()
    try:
        return datetime.fromisoformat(
            raw.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        parsed = parsedate_to_datetime(raw)
        return parsed.date() if parsed else None
    except Exception:
        pass
    # Italian/Spanish RFC-822 dates ("Dom, 27 Dic 2026", AlVolante feed
    # checked 2026-12-28) defeat parsedate_to_datetime; map month names.
    months = {"gen": 1, "ene": 1, "feb": 2, "mar": 3, "apr": 4, "abr": 4,
              "mag": 5, "may": 5, "giu": 6, "jun": 6, "lug": 7, "jul": 7,
              "ago": 8, "set": 9, "sep": 9, "ott": 10, "oct": 10,
              "nov": 11, "dic": 12}
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", raw)
    if m and m.group(2).lower() in months:
        from datetime import date as _date
        try:
            return _date(int(m.group(3)), months[m.group(2).lower()],
                         int(m.group(1)))
        except ValueError:
            return None
    return None


_TBA_OFFICIAL_TERMS = ["reveals", "unveils", "debuts", "introduces",
                       "announces new", "coming in", "world premiere of"]

# --- Auto-show calendar as date anchor (Timo, 2026-12-27) -------------------
# Many premieres are announced only as "debuts at Auto Shanghai" with no
# date in the feed text. backend/shows.json holds the 2027 show calendar
# (multilingual aliases); a show mention + premiere language anchors the
# release date to the show start instead of dropping to TBA. An explicit
# day/month date in the text always wins; the show is still recorded as
# eventName/eventCity for the detail view.
_SHOWS_CACHE: list[dict] | None = None
_SHOW_PREMIERE_TERMS = [
    "premiere", "debut", "unveil", "reveal", "showcase", "present",
    "introduc", "shown at", "show at", "exhibit", "world premiere",
    "weltpremiere", "enthüllt", "vorgestellt", "präsentiert",
    "首发", "亮相", "发布", "全球首发", "初公開", "世界初公開", "公開",
    "デビュー", "発表", "공개", "데뷔", "선보",
    "estreno", "presentación", "première", "présentation", "dévoile",
    "anteprima", "presentazione", "estreia", "apresentação",
    "onthulling", "premiera", "tanıtım", "ra mắt", "giới thiệu",
    "เปิดตัว", "premiér", "πρεμιέρα", "premieră", "премьера", "premiär",
]


def load_shows(path: Path | None = None) -> list[dict]:
    global _SHOWS_CACHE
    if _SHOWS_CACHE is None or path is not None:
        p = path or Path(__file__).parent / "shows.json"
        try:
            _SHOWS_CACHE = json.loads(p.read_text(encoding="utf-8"))["shows"]
        except Exception:
            _SHOWS_CACHE = []
    return _SHOWS_CACHE


def _alias_match(text_low: str, alias: str):
    """Match position of a show alias, or None. Latin aliases need word
    boundaries (bare "SEMA" must not hit inside another word); CJK/Thai/
    Hangul aliases match as substrings. A different year glued to the
    alias ("2026广州车展", "Tokyo Auto Salon 2026") means a past/other
    edition — not the 2027 show in the registry."""
    alias_low = alias.lower()
    if alias_low[0].isascii() or ord(alias_low[0]) < 0x250:
        pattern = r"(?<!\w)" + re.escape(alias_low) + r"(?!\w)"
    else:
        pattern = re.escape(alias_low)
    for m in re.finditer(pattern, text_low):
        around = text_low[max(0, m.start() - 6):m.end() + 6]
        years = re.findall(r"20\d\d", around)
        if years and "2027" not in years:
            continue  # another edition's year, e.g. 2026广州车展
        return m.start()
    return None


def detect_show(text: str) -> dict | None:
    """The registry show mentioned in text (longest alias wins), or None.
    Shows without a 2027 edition (Paris/Geneva/LA) are returned too —
    callers must check dateStatus before anchoring a date to them."""
    low = (text or "").lower()
    best = None  # (alias length, -position, show)
    for show in load_shows():
        for alias in show.get("aliases", []):
            pos = _alias_match(low, alias)
            if pos is not None:
                cand = (len(alias), -pos, show)
                if best is None or cand[:2] > best[:2]:
                    best = cand
    return best[2] if best else None


def show_premiere(text: str) -> dict | None:
    """Show mentioned together with premiere/debut language, or None.
    A passing show mention ("after its Tokyo Auto Salon premiere" in a
    launch story still counts — the caller decides via date alignment
    for backfills; at crawl time the explicit date wins anyway)."""
    show = detect_show(text)
    if show and _contains_any((text or "").lower(), _SHOW_PREMIERE_TERMS):
        return show
    return None


def show_release_date(show: dict) -> dict | None:
    """Anchor date for a show premiere: start day (precision day), or
    month precision when only the month is known. Unannounced/no-edition
    shows never anchor."""
    if not show or not show.get("start") \
            or show.get("dateStatus") in ("unannounced", "none"):
        return None
    from datetime import date as _date
    start = _date.fromisoformat(show["start"])
    if show.get("dateStatus") == "month":
        label = start.strftime("%B %Y")
        return {"start": show["start"], "end": show["end"],
                "precision": "month", "label": label,
                "originalText": f"Premiere at {show['name']} ({show['city']}), "
                                "exact dates not announced yet"}
    label = f"{start.day} {start.strftime('%B %Y')}"
    note = " (show dates expected)" \
        if show.get("dateStatus") == "expected" else ""
    return {"start": show["start"], "end": show["start"],
            "precision": "day", "label": label,
            "originalText": f"Premiere at {show['name']} ({show['city']}){note}"}


def resolve_show_date(explicit: dict | None, show: dict | None,
                      published=None) -> dict | None:
    """Explicit day/month date in the text wins over the show anchor;
    a vague period (quarter/half/year/TBA) or no date at all is
    sharpened to the show start.

    Past-edition guard (2026-12-28): reports FROM last year's edition
    must not anchor to next year's show. The 2026-11 Guangzhou reports
    (Deepal L07, Nissan NX7 launched there) were dated to the
    2027-11-19 Guangzhou show because the registry only holds 2027
    and crawler state was not persisted, so November feed items were
    reprocessed in December. An item published around the previous
    edition (show start minus ~1 year, -7/+45 days) or after the
    show itself never anchors."""
    anchor = show_release_date(show) if show else None
    if explicit and explicit.get("precision") in ("day", "month"):
        return explicit
    if anchor and published is not None:
        from datetime import date as _date, timedelta as _td
        start = _date.fromisoformat(anchor["start"])
        prev_edition = start - _td(days=365)
        if prev_edition - _td(days=7) <= published \
                <= prev_edition + _td(days=45):
            return explicit
        if published > start + _td(days=45):
            return explicit
    return anchor or explicit



# --- Recent official launches (archive seeding, Timo 2026-12-28) -------
# JV/OEM press pages announce launch day itself ("ID. AURA L5上市",
# 17.12.) with no future date in the headline, so the future-date gate
# dropped them and no VW/Audi JV model ever appeared. An official
# (oem/social) launch item published in the current or previous month
# is a real release: date = publication day. It shows in the Timeline
# while its month is current and moves to the Archive afterwards
# (Timo's archive concept; no retroactive old-release crawling --
# older adapter items stay out).
_RECENT_LAUNCH_TERMS = [
    "正式上市", "焕新上市", "重磅上市", "上市", "正式发布并上市",
    "本日発売", "発売開始", "正式発売", "출시",
    "officially launched", "has launched", "launched today",
    "now on sale", "goes on sale", "market launch", "launches in",
    "jetzt erhältlich", "ab sofort erhältlich", "marktstart",
    # AR/FA launch-day wording (official press only, see caller)
    "إطلاق رسمي", "تدشين", "وصلت إلى الأسواق", "به بازار آمد",
    "عرضه شد", "آغاز فروش",
]
_RECENT_LAUNCH_FUTURE = ["即将", "预售", "盲订", "pre-sale", "presale",
                         "will launch", "to launch", "ahead of launch",
                         "発売予定", "출시 예정"]


def recent_launch_date(item: dict, official: bool, today=None) -> dict | None:
    """Publication day as release date for a just-launched official
    announcement, or None. Only current/previous month, so first-run
    adapter backlogs (Sep/Oct launches) do not flood the archive."""
    if not official:
        return None
    text = f"{item['title']}. {item.get('summary', '')}"
    low = text.lower()
    if _contains_any(low, _RECENT_LAUNCH_FUTURE):
        return None
    if not _contains_any(low, _RECENT_LAUNCH_TERMS):
        return None
    today = today or datetime.now(timezone.utc).date()
    published = parse_published(item.get("published"))
    if published is None or published > today:
        return None
    # current or previous calendar month only
    first_this = today.replace(day=1)
    prev_last = first_this.fromordinal(first_this.toordinal() - 1)
    if published < prev_last.replace(day=1):
        return None
    return {"start": published.isoformat(), "end": published.isoformat(),
            "precision": "day",
            "label": f"{published.day} {published.strftime('%B %Y')}",
            "originalText": item["title"][:80]}


def tba_release_date(item: dict, today=None, official: bool = False) -> dict | None:
    """Synthetic TBA period for an announced-but-undated release, or None
    when the item is not clearly future-facing/recent enough.

    start/end span the next year from publication so period-overlap logic
    keeps working, but precision "tba" tells the UI to sort it after
    dated entries and keep it out of the calendar."""
    text = f"{item['title']}. {item.get('summary', '')}"
    low = text.lower()
    if _contains_any(low, _TBA_PAST_TERMS):
        return None
    if not _contains_any(low, _TBA_FUTURE_TERMS) and not (
            official and _contains_any(low, _TBA_OFFICIAL_TERMS)):
        return None
    today = today or datetime.now(timezone.utc).date()
    published = parse_published(item.get("published"))
    if published is None or (today - published).days > TBA_MAX_AGE_DAYS \
            or published > today:
        return None  # archive items must not flood the TBA section
    end = published.replace(year=published.year + 1)
    return {"start": published.isoformat(), "end": end.isoformat(),
            "precision": "tba", "label": "Date TBA",
            "originalText": item["title"][:80]}


def fetch_article_date(item: dict, reference=None,
                       timeout: float = 15.0,
                       terms: tuple[str, ...] = ()) -> dict | None:
    """One polite fetch of a candidate's article page to find the release
    date the truncated feed summary omitted (CnEVPost summaries are
    ~176 chars). Only the date is extracted; article text is never
    stored or republished. Failures return None."""
    url = item.get("link") or ""
    if not url.startswith(("http://", "https://")):
        return None
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if "html" not in (resp.headers.get("Content-Type") or "html"):
                return None
            body = resp.read(800_000)
    except Exception:
        return None
    text = strip_html(body.decode("utf-8", "replace"))
    # Search around launch-ish keywords first (article pages are full of
    # unrelated dates: article date, related-story dates, copyright).
    for m in re.finditer(r"launch|debut|premiere|on sale|deliveries|"
                         r"上市|发布|首发|交付|출시|発売|登場|marktstart|"
                         r"lanzamiento|lancement|lancio|lançamento",
                         text, re.IGNORECASE):
        window = text[max(0, m.start() - 200):m.end() + 200]
        if terms and not any(t.lower() in window.lower() for t in terms):
            continue  # unrelated date elsewhere on the page
        found = normalize_date(strip_legal_sentences(window), reference)
        if found and found["precision"] != "year":
            ref = reference or datetime.now(timezone.utc).date()
            start = found["start"]
            horizon = ref.replace(year=ref.year + 1)
            # Clamp the day: Dec 31 -> Nov 31 does not exist (crash
            # found 2026-12-28 on an old CnEVPost category item).
            month = max(1, horizon.month - 1)
            horizon = horizon.replace(
                month=month,
                day=min(horizon.day, calendar.monthrange(horizon.year, month)[1]))
            if ref.isoformat() <= start <= horizon.isoformat():
                return found
    return None


_LEGAL_TERMS = ("lawsuit", "court", "tribunal", "legal action",
                "legal proceedings", "processo", "gericht", "klage",
                "소송", "法院", "诉讼")


def strip_legal_sentences(text: str) -> str:
    """Drop legal/lawsuit sentences before date extraction: a court date
    is not a release date (BYD Ti7 Brazil took the 11 Nov Hague ruling
    date; the launch promise 'in 2027' was in another sentence)."""
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text or "")
    kept = [p for p in parts
            if not any(t in p.lower() for t in _LEGAL_TERMS)]
    return " ".join(kept) if kept else (text or "")


def _sane_release_date(release_date: dict | None, snippet: str,
                       published) -> dict | None:
    """Reject an exact day invented far in the future. The parser no
    longer rolls a just-passed month-day a year forward (Dec-2027
    cluster), but the LLM fallback / article rescue must not either:
    a day-precision date >300 days after publication whose year is not
    even stated in the snippet is not evidence. Explicitly stated
    far-future dates ("17 December 2027") pass."""
    if not release_date or published is None \
            or release_date.get("precision") != "day":
        return release_date
    try:
        from datetime import date as _date, timedelta as _timedelta
        start = _date.fromisoformat(release_date["start"])
    except (KeyError, ValueError):
        return release_date
    if start > published + _timedelta(days=300) \
            and str(start.year) not in snippet:
        return None
    return release_date


def crawl(sources: list[dict], state: dict, delay: float = 2.0,
          translate_fn=translate.translate_text,
          og_image_fn=fetch_og_image,
          article_date_fn=fetch_article_date) -> tuple[list[dict], dict]:
    """Returns (new release entries, updated state).

    Feed health (operations step, 2026-12-28): every enabled feed's
    outcome (ok / unchanged-304 / empty / fetch- or parse-failed) is
    recorded in state["feedHealth"] with consecutive failure/empty
    streaks carried across runs, so "broken or empty for days" is
    visible in data/crawl-status.json without reading Actions logs
    (which need a GitHub sign-in). Streaks only mean something once
    the state persists between runs (actions/cache, see
    docs/crawl.yml.proposed)."""
    seen: set[str] = set(state.get("seenHashes", []))
    feed_cache: dict = state.get("feeds", {})
    prev_health: dict = state.get("feedHealth", {})
    health: dict = {}
    new_entries = []
    article_fetches = 0  # budget for article-body date rescue (below)
    enabled = [s for s in sources if s.get("enabled")
               and (s.get("feedUrl") or s.get("adapter"))]
    print(f"{len(enabled)} enabled source(s) with verified feeds/adapters "
          f"({len(sources)} registered in total).")
    robots_cache: dict = {}
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def record(label, url, status, items=None, error=None):
        prev = prev_health.get(url, {})
        failed = status in ("fetch_failed", "parse_failed")
        # An adapter yielding 0 items (layout change) or blocked by
        # robots.txt counts towards the empty streak, so the health
        # check warns after 7 runs like for a chronically empty feed.
        emptyish = status in ("empty", "robots_blocked")
        health[url] = {
            "label": label, "status": status, "items": items,
            "error": (str(error)[:160] if error else None),
            "consecutiveFailures":
                prev.get("consecutiveFailures", 0) + 1 if failed else 0,
            "consecutiveEmpty":
                prev.get("consecutiveEmpty", 0) + 1 if emptyish else 0,
            "lastOkAt": prev.get("lastOkAt") if failed or emptyish
                        else today_iso,
        }

    for i, source in enumerate(enabled):
        label = source.get("name") or source["brand"]
        if i:
            time.sleep(delay)  # polite pacing between hosts/requests
        adapter = source.get("adapter")
        url = adapter["url"] if adapter else source["feedUrl"]
        if adapter:
            allowed, crawl_delay = _robots_for(url, robots_cache)
            if not allowed:
                print(f"  ! {label}: robots.txt disallows {url}; skipping")
                record(label, url, "robots_blocked",
                       error="robots.txt disallows adapter URL")
                continue
            if crawl_delay > delay:
                time.sleep(min(crawl_delay, 30))
        try:
            if adapter:
                body, cache_entry = fetch(
                    url, feed_cache.get(url, {}),
                    method=adapter.get("method", "GET"),
                    body=adapter.get("body"),
                    accept="text/html, application/json")
            else:
                body, cache_entry = fetch(url, feed_cache.get(url, {}))
        except Exception as e:  # one bad source must not kill the run
            print(f"  ! {label}: fetch failed ({e}); skipping")
            record(label, url, "fetch_failed", error=e)
            continue
        feed_cache[url] = cache_entry
        if body is None:
            print(f"  = {label}: unchanged (304/hash)")
            record(label, url, "unchanged")
            continue
        try:
            # Cap per feed: some press feeds carry 1000+ archive items;
            # feeds are newest-first, daily runs only need the head.
            items = parse_adapter_items(body, adapter) if adapter \
                else parse_feed(body)[:60]
        except (ET.ParseError, ValueError, KeyError, re.error) as e:
            print(f"  ! {label}: feed parse failed ({e}); skipping")
            record(label, url, "parse_failed", error=e)
            continue
        record(label, url, "ok" if items else "empty", items=len(items))
        fresh = 0
        for item in items:
            h = item_hash(item["title"], item["link"])
            if h in seen:
                continue  # dedupe: unchanged/known items cost nothing further
            seen.add(h)
            if not looks_like_release(item):
                continue
            snippet = f"{item['title']}. {item['summary']}"
            published = parse_published(item.get("published"))
            release_date = _sane_release_date(
                normalize_date(strip_legal_sentences(snippet), published)
                or llm_fallback.normalize_with_llm(snippet),
                snippet, published)
            # Auto-show date anchor: "debuts at Auto Shanghai" without a
            # stated date gets the show start; an explicit day/month in
            # the text wins, the show is recorded either way.
            show = show_premiere(snippet)
            if show:
                release_date = resolve_show_date(release_date, show,
                                                 published)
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
                brand = normalize_brand_name(source["brand"])
                brand_country = source["country"]
                # A parent channel announcing its sub-brand's model is
                # still that sub-brand's entry (BYD channel, Denza Z).
                override = _sub_brand_override(item["title"], brand, 0,
                                               sources)
                if override:
                    brand, brand_country = override
            if not release_date and article_date_fn is not None \
                    and article_fetches < 40:
                # Truncated summaries often omit the date that the
                # article body states; one polite fetch per candidate.
                article_fetches += 1
                release_date = article_date_fn(item, published, terms=(brand,))
            if not release_date:
                # Announced but undated (pre-sale/teaser/official
                # images): keep as "date TBA" instead of dropping the
                # model entirely — the biggest funnel loss found in
                # the 2026-12-26 diagnosis.
                release_date = tba_release_date(item, official=source.get("type") in ("oem", "social"))
            if not release_date or release_date["precision"] == "year":
                # Just-launched official announcement (JV press pages
                # announce launch day, no future date): keep with the
                # publication day; Timeline this month, Archive after.
                recent = recent_launch_date(
                    item, official=source.get("type") in ("oem", "social"))
                if recent:
                    release_date = recent
            if not release_date:
                continue  # no date and not a clear future announcement
            today = datetime.now(timezone.utc).date()
            if release_date["end"] < today.isoformat():
                # Past dates only as recent official launches (above),
                # which land in the Archive once their month is over.
                first_this = today.replace(day=1)
                prev_first = first_this.fromordinal(
                    first_this.toordinal() - 1).replace(day=1)
                if release_date["end"] < prev_first.isoformat():
                    continue  # older than previous month: no backfill
            if release_date["precision"] == "year" \
                    and int(release_date["start"][:4]) < today.year:
                # Only a past year is dead: "to launch in <this year>"
                # is still upcoming (year end is in the future). The
                # old <= dropped every current-year announcement and
                # broke the night crawl on 2027-01-01 (Lynk & Co test).
                continue
            release_kind, market = classify_release(
                item["title"], item["summary"], source.get("country"))
            model = model_from_title(item["title"], brand, item["summary"])
            confidence = classify_confidence(
                source.get("type"), item["title"], item["summary"],
                has_date=bool(release_date))
            if not model:
                # No clean model token: a headline fragment must not
                # become the model. Skip, unless this is a strong OEM
                # world premiere (official channel + world-premiere
                # signal), which is kept as an unnamed announcement at
                # rumour confidence until a later report names it.
                strong_oem_premiere = source.get("type") in ("oem", "social") \
                    and (release_kind == "world_premiere"
                         or _contains_any(item["title"].lower(),
                                          _WORLD_PREMIERE_TERMS))
                # Unnamed but clearly announced model(s) (Geely Brussels
                # 2026-12-28): keep as "Unknown model", never invent a
                # name from the headline fragment (Timo).
                unnamed_announced = bool(re.search(
                    # "first battery-swap model" (Lynk & Co,
                    # 2026-12-31) is an unnamed announcement too.
                    r"\b(?:two|2|new|first|unnamed|yet unnamed)\b[^.]{0,40}"
                    r"\b(?:models?|sedan|suv|hatchback|estate)\b",
                    item["title"].lower())) and bool(
                    show_premiere(item["title"])
                    or _contains_any(item["title"].lower(), STRONG_KEYWORDS))
                if unnamed_announced:
                    strong_oem_premiere = True
                if not strong_oem_premiere:
                    continue
                model = "Unknown model"
                confidence = "rumour"
            fresh += 1
            image_url = press_image(source, item)
            # Attribution always travels with the photo (gate requires
            # it); feed-declared images credit the article itself.
            image_credit_url = item["link"] if image_url else None
            if not image_url and og_image_fn is not None:
                # Feed declared no image (typical for OEM press feeds):
                # one polite fetch of the official press page for its
                # og:image. News sources never reach this (fetch_og_image
                # gates on type + official domain).
                image_url = og_image_fn(source, item)
                if image_url:
                    image_credit_url = item["link"]
            variant_kind, derivative_type = classify_variant(
                item["title"], item["summary"], model)
            official_source = source.get("type") in ("oem", "social")
            confidence_score, score_reasons = score_new_entry(
                {"brand": brand, "model": model,
                 "releaseDate": release_date,
                 "confidence": confidence,
                 "releaseKind": release_kind,
                 "eventName": show["name"] if show else None,
                 "details": extract_details(item["title"],
                                            item["summary"])},
                item["title"], item["summary"],
                source_type=source.get("type"),
                official=official_source, published=published)
            entry = {
                "id": f"crawl-{h[:12]}",
                "brand": brand,
                "brandCountry": brand_country,
                "model": model,
                "releaseDate": release_date,
                # Press image only from OEM press / official YouTube
                # feeds (press_image); news photos are never hotlinked.
                "imageUrl": image_url,
                "imageSource": (source.get("brand") or label)
                               if image_url else None,
                # Official press page the photo came from (attribution
                # link in the detail view).
                "imageCreditUrl": image_credit_url,
                # Remote original once the photo is localised/resized
                # into assets/photos/ (localize_images); None until then.
                "imageOriginalUrl": None,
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
                # Auto show the premiere is tied to (backend/shows.json),
                # shown in the detail view; None when not show-bound.
                "eventName": show["name"] if show else None,
                "eventCity": show["city"] if show else None,
                "confidence": confidence,
                # Quarantine scoring (2026-12-31): official sources
                # bypass; uncertain news entries wait in
                # data/quarantine.json (partition_new_entries).
                "confidenceScore": confidence_score,
                "scoreReasons": score_reasons,
                "officialSource": official_source,
                # New model vs derivative of an existing model
                # (police/L/performance/facelift/...), see classify_variant.
                "variantKind": variant_kind,
                "derivativeType": derivative_type,
                "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                # Explicit specs stated in title/summary only.
                "details": extract_details(item["title"], item["summary"]),
            }
            # Description in EN+DE, translated once here (server-side);
            # the frontend only renders the selected UI language.
            original = f"{item['title']}. {item['summary']}".strip()
            source_lang = translate.detect_language(original, source.get("language"))
            _mark_photo_placeholder(
                entry, _photo_placeholder_note(entry))
            entry["description"] = translate.build_description(
                entry, original, source_lang, translate_fn)
            if entry["description"]["method"] == "template":
                entry["description"]["attempts"] = 1  # retried on later runs
            new_entries.append(entry)
        print(f"  + {label}: {len(items)} items, {fresh} new release candidate(s)")
    failed = [h for h in health.values()
              if h["status"] in ("fetch_failed", "parse_failed")]
    empty = [h for h in health.values()
             if h["status"] in ("empty", "robots_blocked")]
    print(f"Feed health: {len(health) - len(failed) - len(empty)} ok/"
          f"unchanged, {len(empty)} empty, {len(failed)} failed "
          f"of {len(health)} enabled feeds.")
    state = {"seenHashes": sorted(seen), "feeds": feed_cache,
             "feedHealth": health}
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
# all sources collected. Same release = same canonical brand + same
# normalised model + overlapping or adjacent period (starts within ~45
# days), even when releaseKind/market/eventPhase differ slightly between
# reports (2026-12-26 cleanup pairs: Denza Z late-Dec vs 29 Dec, Freelander
# Jan vs H1, ID. Tiguan Q1 world-premiere vs Early showcar, Zeekr 001
# launch vs deliveries same day, Mahindra Beacon vs Beacon Electric SUV).
# Canonicalisation is sub-brand aware only when the model itself names the
# sub-brand: BYD + "Denza Z" == Denza + "Z", Chery + "Freelander 8" ==
# Freelander + "8", but BYD + "Z" alone never merges into Denza.
# NOT duplicates: different country markets (BYD Ti7 KR vs AU stay two
# entries; a region code vs a country, EU vs DE, is only a reporting
# difference), a world premiere vs a specific country market premiere,
# periods that neither overlap nor start within ~45 days (premiere in
# January vs deliveries in June), "Unknown model" placeholders, and demo
# entries (editorial placeholders, removed as a block).

def _normalize_name(text: str) -> str:
    return "".join(c for c in (text or "").lower() if c.isalnum())


def _canonical_brand(brand: str) -> str:
    return _normalize_name(normalize_brand_name(
        BRAND_ALIASES.get((brand or "").lower(), brand)))


def _extracted_model(brand: str, model: str) -> str:
    """Model as extraction would name it today, so legacy headline-fragment
    models ("to launch Denza Z electric supercar", "长城ORA 5混动版马来西亚")
    canonicalise to the same key as their clean twin. Multi-model lists
    ("7GT / 9X / 8X") stay whole."""
    model = model or ""
    if " / " in model:
        return model
    return model_from_title(model, brand) or model


# Same car under a translated/alternate model name, per brand:
# normalised alias -> normalised canonical model. BYD's Ocean flagship
# MPV 海鲸 is "Haijing" (pinyin, Gasgoo) and "Whale" (English
# translation, CnEVPost) -- one car, unveiled Guangzhou 27 Nov 2026,
# China launch Q1 2027 (duplicate merged 2027-01-01).
_MODEL_ALIASES = {
    "byd": {"whale": "haijing"},
}


def _normalize_model(brand: str, model: str) -> str:
    norm = _normalize_name(_extracted_model(brand, model))
    # Wording glued onto older extractions is not part of the name:
    # rumour adverbs ("Ti7 reportedly"), body/powertrain descriptors
    # ("Beacon Electric SUV", "Juke Electric", "ORA 5 HEV" vs "ORA 5").
    suffixes = ("reportedly", "allegedly", "rumoured", "rumored",
                "electricsuv", "electric", "suvs", "suv", "facelifts",
                "facelift", "hybrid", "phev", "hev", "ev")
    changed = True
    while changed:
        changed = False
        for word in suffixes:
            if norm.endswith(word) and len(norm) > len(word):
                norm = norm[:-len(word)]
                changed = True
    # Brand/sub-brand prefix is attribution, not model identity:
    # "BYD Ti7" == "Ti 7", "Denza Z" == "Z" (brand checked separately).
    for prefix in {_canonical_brand(brand), "denza", "ora",
                   "freelander", "tank", "fangchengbao", "yangwang",
                   "firefly", "onvo"}:
        if prefix and norm.startswith(prefix) and len(norm) > len(prefix):
            norm = norm[len(prefix):]
            break
    # Translated/alternate model names are the same car (see
    # _MODEL_ALIASES): BYD "Whale" dedupes against "Haijing".
    return _MODEL_ALIASES.get(_canonical_brand(brand), {}).get(norm, norm)


def _canonical_pair(brand: str, model: str) -> tuple[str, str]:
    """(canonical brand, normalised model) for duplicate detection."""
    canonical = _canonical_brand(brand)
    extracted = _extracted_model(brand, model).lower()
    for sub in ("denza", "ora", "freelander", "tank", "fangchengbao",
                "yangwang", "firefly", "onvo"):
        if extracted.startswith(sub) and len(extracted) > len(sub):
            canonical = sub  # model names its sub-brand (see above)
            break
    return canonical, _normalize_model(brand, model)


def _period(entry: dict) -> tuple[str, str] | None:
    date = entry.get("releaseDate") or {}
    start = date.get("start")
    return (start, date.get("end") or start) if start else None


_REGION_MARKETS = {"EU", "AS", "NA", "SA", "AF", "OC", "ME"}


def _periods_adjacent(period_a: tuple[str, str],
                      period_b: tuple[str, str]) -> bool:
    if period_a[0] <= period_b[1] and period_b[0] <= period_a[1]:
        return True  # overlapping periods (incl. vague year/half/TBA)
    try:
        from datetime import date as _date
        start_a = _date.fromisoformat(period_a[0])
        start_b = _date.fromisoformat(period_b[0])
    except ValueError:
        return False
    return abs((start_a - start_b).days) <= 45


def is_duplicate(a: dict, b: dict) -> bool:
    """Same release reported twice? (See section comment above.)"""
    if a.get("isDemo") or b.get("isDemo"):
        return False
    pair_a = _canonical_pair(a.get("brand", ""), a.get("model", ""))
    pair_b = _canonical_pair(b.get("brand", ""), b.get("model", ""))
    if not pair_a[1] or pair_a[0] != pair_b[0]:
        return False
    if pair_a[1] != pair_b[1]:
        # "3" vs "3 Hot Hatch Prototype" (Mazda, Tokyo Auto Salon):
        # bare model + descriptor suffix is the same release.
        short, long = sorted((pair_a[1], pair_b[1]), key=len)
        if not (long.startswith(short) and long[len(short):] in (
                "hothatchprototype", "prototype", "concept",
                "hothatch", "showcar")):
            return False
    if pair_a[1] in ("announcedmodel", "unknownmodel"):
        return False  # unnamed placeholders are not the same car
    period_a, period_b = _period(a), _period(b)
    if not period_a or not period_b:
        return False
    market_a = (a.get("market") or {}).get("code")
    market_b = (b.get("market") or {}).get("code")
    if market_a and market_b and market_a != market_b \
            and market_a not in _REGION_MARKETS \
            and market_b not in _REGION_MARKETS:
        return False  # different countries: BYD Ti7 KR vs AU
    # A world premiere and a specific country's market premiere are two
    # events; other kind differences (world vs showcar, market vs none)
    # are reporting differences for the same overlapping release.
    kinds = {a.get("releaseKind"), b.get("releaseKind")}
    if kinds == {"world_premiere", "market_premiere"} \
            and (market_a or market_b):
        return False
    # eventPhase no longer blocks: launch vs deliveries reported for the
    # same day/period are the same release (Zeekr 001, Freelander 8);
    # genuinely separate phases are separated by their periods instead.
    if _periods_adjacent(period_a, period_b):
        return True
    # Official delay (Timo 2026-12-28): same release officially moved
    # later by more than the adjacency window is still the same entry,
    # not a second one. Both sides must be official (confirmed) and
    # within a year, so annual model-year successors stay separate.
    if _official_entry(a) and _official_entry(b):
        from datetime import date as _date
        try:
            gap = abs((_date.fromisoformat(period_a[0])
                       - _date.fromisoformat(period_b[0])).days)
        except ValueError:
            return False
        return gap <= 366 and (_is_delay(a.get("releaseDate"),
                                         b.get("releaseDate"))
                               or _is_delay(b.get("releaseDate"),
                                            a.get("releaseDate")))
    return False


def _entry_sources(entry: dict) -> list[dict]:
    sources = entry.get("sources") or (
        [entry["source"]] if entry.get("source") else [])
    return [dict(s) for s in sources if s]


# Query params that identify the feed/campaign, not the article. The
# same CnEVPost article arrived via two brand feeds with different
# ?ref= values and counted as a "second source", promoting a
# score-60 entry out of quarantine (night crawl 2026-12-31).
_TRACKING_PARAMS = {"ref", "fbclid", "gclid", "dclid", "msclkid",
                    "mc_cid", "mc_eid", "igshid", "_ga", "output"}


def _canonical_source_url(url: str | None) -> str:
    """Article identity for source counting/dedupe: scheme/host
    lowercased (www. dropped), fragment and tracking params
    (ref/utm_*/click ids) stripped, remaining params sorted,
    trailing slash dropped. Non-URL values pass through stripped."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urllib.parse.urlparse(raw)
    if not parts.netloc:
        return raw
    host = parts.hostname or ""
    if host.startswith("www."):
        host = host[4:]
    if parts.port:
        host = f"{host}:{parts.port}"
    query = urllib.parse.urlencode(sorted(
        (k, v) for k, v in urllib.parse.parse_qsl(
            parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS
        and not k.lower().startswith("utm_")))
    path = parts.path.rstrip("/") or "/"
    return urllib.parse.urlunparse(
        (parts.scheme.lower() or "https", host, path, "", query, ""))


_CONFIDENCE_RANK = {None: 0, "rumour": 1, "likely": 2, "confirmed": 3}
_PRECISION_RANK = {"day": 6, "month": 5, "quarter": 4, "season": 3,
                   "part_of_year": 3, "half": 2, "year": 1}


def _merge_pair(primary: dict, other: dict) -> dict:
    """Fold `other` into `primary` (mutated): richest fields win,
    sources are collected, earliest createdAt is kept, the primary's
    id/source stay stable for links and the blocklist. Brand/model adopt
    the cleaner twin (Denza over BYD for a Denza Z, a clean model over a
    headline fragment) so merging also repairs legacy entries."""
    # Same article via two feeds (only ?ref= differs) is one source,
    # not two (2026-12-31): dedupe on the canonical article URL.
    def source_key(s):
        return _canonical_source_url(s.get("url")) \
            or f"name:{s.get('name')}"
    seen = {source_key(s) for s in _entry_sources(primary)}
    sources = _entry_sources(primary)
    for source in _entry_sources(other):
        if source_key(source) not in seen:
            sources.append(source)
            seen.add(source_key(source))
    if sources:
        primary["sources"] = sources
        primary["source"] = sources[0]  # singular field kept for compat
    # Editorial lock (2026-12-27): an entry with a manually curated
    # description keeps its curated model/date/details/badges; a fresh
    # crawl twin may only add sources and a photo. (Xiaomi SU7 Ultra was
    # overwritten to "SU7" with wrong specs, ID. Tiguan to "Sports car".)
    # createdAt (date added; drives the app's "new in the last 7 days"
    # count) always keeps the earliest value, editorial lock or not.
    created = [e["createdAt"] for e in (primary, other) if e.get("createdAt")]
    if created:
        primary["createdAt"] = min(created)
    # Show attribution may be filled in even under the editorial lock
    # (like sources/photo it adds information, never overwrites curated
    # model/date/details).
    if not primary.get("eventName") and other.get("eventName"):
        primary["eventName"] = other["eventName"]
        primary["eventCity"] = other.get("eventCity")
    if (primary.get("description") or {}).get("method") == "manual":
        if not primary.get("imageUrl") and other.get("imageUrl"):
            for f in ("imageUrl", "imageSource", "imageCreditUrl",
                      "imageOriginalUrl", "photoIsPlaceholder",
                      "photoNote"):
                primary[f] = other.get(f)
        return primary
    primary["brand"] = normalize_brand_name(primary.get("brand", ""))
    pair_brand = _canonical_pair(primary.get("brand", ""),
                                 primary.get("model", ""))[0]
    if _canonical_brand(other.get("brand", "")) == pair_brand \
            and _canonical_brand(primary["brand"]) != pair_brand:
        primary["brand"] = normalize_brand_name(other.get("brand", ""))
        if other.get("brandCountry"):
            primary["brandCountry"] = other["brandCountry"]
    def model_quality(entry):
        model = entry.get("model", "")
        return (bool(_clean_model(model, entry.get("brand", ""))),
                -len(model))
    if model_quality(other) > model_quality(primary):
        primary["model"] = other.get("model", "")
    # Repair legacy attribution/naming on the merged entry: a Denza/ORA
    # model under its parent brand becomes that sub-brand, and a model
    # that only cleans to a shorter name ("'s Denza Z" -> "Denza Z")
    # is stored cleaned. (Freelander/Tank keep parent attribution.)
    if pair_brand in ("denza", "ora"):
        primary["brand"] = {"denza": "Denza", "ora": "ORA"}[pair_brand]
    cleaned_model = _clean_model(primary.get("model", ""),
                                 primary["brand"]) \
        or _extracted_model(primary["brand"], primary.get("model", ""))
    if cleaned_model and cleaned_model != primary.get("model"):
        primary["model"] = cleaned_model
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
    # Exception (Timo 2026-12-28): a securely later date from an official
    # source replacing an official date is a delay and wins even at equal
    # precision, so the entry actually moves.
    rank = lambda e: _PRECISION_RANK.get(  # noqa: E731
        (e.get("releaseDate") or {}).get("precision"), 0)
    if rank(other) > rank(primary) or (
            _is_delay(primary.get("releaseDate"), other.get("releaseDate"))
            and _official_entry(primary) and _official_entry(other)):
        primary["releaseDate"] = copy.deepcopy(other["releaseDate"])
    if _CONFIDENCE_RANK.get(other.get("confidence"), 0) \
            > _CONFIDENCE_RANK.get(primary.get("confidence"), 0):
        primary["confidence"] = other.get("confidence")
    for field in ("logoUrl", "brandCountry"):
        if not primary.get(field) and other.get(field):
            primary[field] = copy.deepcopy(other[field])
    # Richest kind/market win: world premiere over showcar, a specific
    # country market over a region or none.
    kind_rank = {None: 0, "showcar": 1, "market_premiere": 2,
                 "world_premiere": 3}
    if kind_rank.get(other.get("releaseKind"), 0) \
            > kind_rank.get(primary.get("releaseKind"), 0):
        primary["releaseKind"] = other.get("releaseKind")
    market_a = (primary.get("market") or {}).get("code")
    market_b = (other.get("market") or {}).get("code")
    if market_b and (not market_a
                     or (market_a in _REGION_MARKETS
                         and market_b not in _REGION_MARKETS)):
        primary["market"] = copy.deepcopy(other["market"])
    # Image and its attribution always travel together.
    if not primary.get("imageUrl") and other.get("imageUrl"):
        primary["imageUrl"] = other["imageUrl"]
        primary["imageSource"] = other.get("imageSource")
        primary["imageCreditUrl"] = other.get("imageCreditUrl")
        primary["imageOriginalUrl"] = other.get("imageOriginalUrl")
        _mark_photo_placeholder(
            primary, other.get("photoNote")
            if other.get("photoIsPlaceholder") else None)
    # Richest phase wins: premiere over launch over deliveries.
    phase_rank = {None: 0, "unknown": 0, "deliveries": 1, "launch": 2,
                  "premiere": 3}
    if phase_rank.get(other.get("eventPhase"), 0) \
            > phase_rank.get(primary.get("eventPhase"), 0):
        primary["eventPhase"] = other.get("eventPhase")
    # A classified variant beats an unclassified primary; the pair
    # (variantKind, derivativeType) always travels together.
    if not primary.get("variantKind") and other.get("variantKind"):
        primary["variantKind"] = other["variantKind"]
        primary["derivativeType"] = other.get("derivativeType")
    return primary


def _official_entry(entry: dict) -> bool:
    """Official-source entry: confidence "confirmed" is only assigned
    to OEM press / official social sources (classify_confidence)."""
    return entry.get("confidence") == "confirmed"


def _is_delay(old: dict | None, new: dict | None) -> bool:
    """Securely later: new period starts after the old period ends
    (no overlap = not a refinement within the prediction). TBA never."""
    if not old or not new:
        return False
    if old.get("precision") == "tba" or new.get("precision") == "tba":
        return False
    try:
        return new["start"] > (old.get("end") or old["start"])
    except (KeyError, TypeError):
        return False


# Image fields deliberately excluded: a pure photo change/swap is
# not a content update and must not stamp an Update badge or a
# false updatedAt date (Mercedes-AMG GT 53, 2026-12-31).
_UPDATE_FIELDS = ("releaseDate", "description", "details",
                  "model", "confidence", "eventName", "releaseKind",
                  "market", "eventPhase", "variantKind")


def _mark_crawler_update(entry: dict, before: dict, other: dict,
                         today: str) -> None:
    """Stamp updatedAt/updateKind after a real crawler merge changed an
    existing entry (Timo 2026-12-28). Only called from the crawler's
    merge path, so manual repo edits never trigger a badge. "delay"
    needs old AND new dates official; anything else changed = "update".
    A just-added entry keeps no update badge (it is already new)."""
    if entry.get("createdAt") == today:
        return
    if all(entry.get(f) == before.get(f) for f in _UPDATE_FIELDS):
        return
    kind = "update"
    if (_is_delay(before.get("releaseDate"), entry.get("releaseDate"))
            and _official_entry(before) and _official_entry(other)):
        kind = "delay"
    entry["updatedAt"] = today
    entry["updateKind"] = kind

def dedupe_releases(releases: list[dict],
                    existing_ids: set[str] | None = None,
                    new_ids: set[str] | None = None,
                    today: str | None = None) -> tuple[list[dict], int]:
    """Merge duplicate releases; returns (deduped, number merged away).
    Earlier entries are primary (existing data before new crawl results),
    so ids and editorial fixes stay stable. When existing/new ids are
    given (real crawler run via merge()), an existing entry changed by
    a new crawl twin gets updatedAt/updateKind for the Update/Delay
    badge; manual edits never pass through here."""
    kept: list[dict] = []
    merged = 0
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for entry in releases:
        entry = copy.deepcopy(entry)
        match = next((k for k in kept if is_duplicate(k, entry)), None)
        if match is None:
            kept.append(entry)
        else:
            before = copy.deepcopy(match)
            _merge_pair(match, entry)
            if (existing_ids is not None and new_ids is not None
                    and match["id"] in existing_ids
                    and entry["id"] in new_ids):
                _mark_crawler_update(match, before, entry, today)
            merged += 1
    return kept, merged



# Parent brands the gate accepts for a sub-brand entry whose headline
# names only the parent. _SUB_BRAND_PARENTS covers the sub-brands with
# a headline override pattern; these have none (no override needed),
# plus Ken Okuyama Design, an independent studio whose headlines name
# Ferrari (Enzo designer, 2026-12-29).
_GATE_EXTRA_PARENTS = {"Nevo": "Changan", "Deepal": "Changan",
                       "Mercedes-AMG": "Mercedes-Benz",
                       "Ken Okuyama Design": "Ferrari"}


def _is_parent_brand(brand: str | None, detected: str) -> bool:
    parent = _SUB_BRAND_PARENTS.get(brand or "",
                                    _GATE_EXTRA_PARENTS.get(brand or ""))
    if parent is None:
        return False
    parents = parent if isinstance(parent, tuple) else (parent,)
    return normalize_brand_name(detected) in {
        normalize_brand_name(p) for p in parents}


def gate_violations(entry: dict, sources: list[dict] | None = None,
                    for_sanitation: bool = False) -> list[str]:
    """Per-entry data-quality-gate checks (single source of truth).

    The workflow gate (TestCurrentDataQualityGate) and merge()
    sanitation both use this, so any per-entry junk the gate would
    reject is dropped+logged by sanitation instead of failing the
    whole crawl run (2026-12-28, twice). Structural corruption
    (demo entries, duplicate ids/entries, stale note) stays gate-only.
    for_sanitation skips description en/de: enrich_descriptions()
    fills those after merge(), before the gate runs.
    """
    violations = []
    desc = entry.get("description") or {}
    original = desc.get("original", "")
    if entry.get("confidence") not in ("confirmed", "likely", "rumour"):
        violations.append("confidence")
    sources_list = entry.get("sources") or []
    source = entry.get("source") or {}
    if not sources_list or sources_list[0] != source:
        violations.append("sources-mismatch")
    if not str(source.get("url") or "").startswith("http"):
        violations.append("source-url")
    if entry.get("eventPhase") not in EVENT_PHASES:
        violations.append("eventPhase")
    if entry.get("releaseKind") in ("world_premiere", "showcar") \
            and entry.get("eventPhase") != "premiere":
        violations.append("premiere-phase")
    if entry.get("releaseKind") == "market_premiere" \
            and entry.get("eventPhase") not in ("premiere", "launch",
                                                "deliveries"):
        violations.append("market-premiere-phase")
    # Details: a merged duplicate twin may legitimately contribute
    # specs the primary original does not state (union), so extra
    # fields are fine — contradicting the primary original is not.
    if desc.get("method") != "manual":
        stored = dict(entry.get("details") or {})
        stored.pop("highlights", None)
        extracted = dict(extract_details(original) or {})
        extracted.pop("highlights", None)
        for key, value in extracted.items():
            if key not in stored or stored[key] == value:
                continue
            if key == "drivetrain" and isinstance(stored[key], str) \
                    and set(value.split(" + ")) <= set(
                        stored[key].split(" + ")):
                continue  # twin added a drivetrain variant
            if key == "price" and isinstance(stored[key], dict) \
                    and stored[key].get("amount") == value.get("amount") \
                    and stored[key].get("currency") == value.get("currency"):
                continue  # approx/range enrichment
            violations.append(f"details-contradiction:{key}")
    if bool(entry.get("imageUrl")) != bool(entry.get("imageSource")):
        violations.append("image-source-mismatch")
    if entry.get("imageUrl") and not str(
            entry.get("imageCreditUrl") or "").startswith("http"):
        violations.append("image-credit")
    if entry.get("photoIsPlaceholder") and (
            not entry.get("imageUrl")
            or entry.get("photoNote") not in (
                "previous_generation", "concept")):
        violations.append("photo-placeholder")
    if not for_sanitation and not (desc.get("en") and desc.get("de")):
        violations.append("description-languages")
    reason = rejection_reason({"title": original[:160],
                               "summary": original})
    if reason:
        violations.append(f"rejected:{reason}")
    model = (entry.get("model") or "").strip()
    if model.lower() == (entry.get("brand") or "").lower():
        violations.append("model-is-brand")
    if re.search(r"\b(jutaan|million|millones)\b", model, re.IGNORECASE):
        violations.append("price-as-model")
    if sources is not None and entry.get("brand") != "EMTA":
        # EMTA: brand not named in source headline; editorially
        # identified (Chery-backed EMT venture).
        detected = detect_brand(original[:160], sources)
        if detected is None:
            violations.append("brand-undetectable")
        elif detected[0] != entry.get("brand") and not _is_parent_brand(
                entry.get("brand"), detected[0]):
            # Headlines naming the parent are correct attribution for
            # a sub-brand entry ("BYD Shark" is a Fangchengbao,
            # 2026-12-30); _is_parent_brand covers _SUB_BRAND_PARENTS
            # plus Nevo/Deepal (Changan), Mercedes-AMG and the
            # Ken Okuyama Design studio (Ferrari headlines).
            violations.append(f"brand-mismatch:{detected[0]}")
    return violations


# --- Quarantine: check first, then live (Timo 2026-12-31) ------------------
# New entries below the publish score (and not official, not a twin of
# a live entry, not confirmed by a second source) wait in
# data/quarantine.json -- same entry shape as releases.json plus a
# "quarantine" audit block -- instead of reaching the app. The daily
# check reviews them semantically against their source and promotes
# or rejects them with backend/promote_quarantine.py; promotion is a
# data-only change (releases.json + quarantine.json), no code update.
# A second, different source reporting the same release promotes
# automatically on the next crawl. Existing live entries are
# grandfathered and never demoted.

def _entry_source_urls(entry: dict) -> set[str]:
    """Canonical article URLs (tracking params stripped), so the
    same article via two feeds never counts as a second source."""
    return {_canonical_source_url(s.get("url"))
            for s in _entry_sources(entry) if s.get("url")}


def _quarantine_wrap(entry: dict, reason: str, today: str) -> dict:
    entry = copy.deepcopy(entry)
    entry["quarantine"] = {
        "score": entry.get("confidenceScore"),
        "reasons": entry.get("scoreReasons") or [],
        "tier": ("low" if (entry.get("confidenceScore") or 0)
                 < QUARANTINE_LOW_SCORE else "uncertain"),
        "reason": reason,
        "quarantinedAt": today,
    }
    return entry


def partition_new_entries(new_entries: list[dict],
                          existing_releases: list[dict],
                          quarantine_entries: list[dict] | None = None,
                          blocked_ids: set[str] | None = None,
                          today: str | None = None
                          ) -> tuple[list[dict], list[dict], dict]:
    """Split new crawl entries into (publish, quarantine, funnel).

    Publish: official sources, score >= QUARANTINE_PUBLISH_SCORE,
    twins of live entries (updates/delays to a verified release),
    and entries a second different source confirms. Hard-reject:
    blocklisted ids and proven non-vehicles (rejection_reason).
    Everything else quarantines; score alone never deletes.
    `quarantine` returned is the full pending list (previous
    pending minus promoted, plus newly quarantined)."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    blocked = blocked_ids or set()
    pending = [copy.deepcopy(e) for e in (quarantine_entries or [])
               if e.get("id") not in blocked]
    publish: list[dict] = []
    funnel = {"candidates": len(new_entries), "published": 0,
              "quarantined": 0, "promotedSecondSource": 0,
              "rejectedHard": 0, "rejectedBlocked": 0,
              "duplicateOfLive": 0, "officialBypass": 0}
    held: list[dict] = []
    for entry in new_entries:
        entry = copy.deepcopy(entry)
        entry.pop("quarantine", None)
        if entry.get("id") in blocked:
            funnel["rejectedBlocked"] += 1
            continue
        original = (entry.get("description") or {}).get("original", "")
        reason = rejection_reason({"title": original[:160],
                                   "summary": original})
        if reason:
            funnel["rejectedHard"] += 1
            print(f"  - hard reject {entry.get('brand')} "
                  f"{entry.get('model')}: {reason}")
            continue
        if any(is_duplicate(live, entry) for live in existing_releases):
            funnel["duplicateOfLive"] += 1
            publish.append(entry)  # merge() folds it into the live twin
            continue
        if entry.get("officialSource") or _official_entry(entry):
            funnel["officialBypass"] += 1
            publish.append(entry)
            continue
        if (entry.get("confidenceScore") or 0) >= QUARANTINE_PUBLISH_SCORE:
            publish.append(entry)
            continue
        held.append(entry)
    # Second-source confirmation: a held entry reported by a
    # different source than a pending quarantine entry (or another
    # held entry from this crawl) is verified enough to publish;
    # merge() dedupes the pair and collects both sources.
    # Low-score entries (< QUARANTINE_LOW_SCORE) never confirm each
    # other: on 2027-01-02 a score-25 non-car (air-conditioner
    # warranty) reached the app this way. Two weak signals are not
    # verification; they wait for the semantic daily check.
    def _confirmable(e: dict) -> bool:
        return (e.get("confidenceScore") or 0) >= QUARANTINE_LOW_SCORE

    still_held: list[dict] = []
    for entry in held:
        urls = _entry_source_urls(entry)
        twin_pending = next(
            (q for q in pending if is_duplicate(q, entry)
             and _confirmable(entry) and _confirmable(q)
             and not (_entry_source_urls(q) & urls)), None)
        twin_held = next(
            (h for h in held if h is not entry
             and is_duplicate(h, entry)
             and _confirmable(entry) and _confirmable(h)
             and not (_entry_source_urls(h) & urls)), None)
        if twin_pending is not None:
            pending.remove(twin_pending)
            promoted = copy.deepcopy(twin_pending)
            promoted.pop("quarantine", None)
            promoted["promotedAt"] = today
            promoted["promotedBy"] = "second-source"
            publish.append(promoted)
            publish.append(entry)
            funnel["promotedSecondSource"] += 1
        elif twin_held is not None:
            publish.append(entry)
            funnel["promotedSecondSource"] += 1
        elif any(q.get("id") == entry.get("id") for q in pending):
            pass  # same item re-crawled; already pending, keep first
        elif any(is_duplicate(q, entry) for q in pending + still_held):
            pass  # same-source twin of a pending entry: no new signal
        else:
            still_held.append(entry)
    for entry in still_held:
        pending.append(_quarantine_wrap(
            entry, "below-publish-score", today))
        funnel["quarantined"] += 1
        print(f"  ? quarantine {entry.get('brand')} "
              f"{entry.get('model')} "
              f"(score {entry.get('confidenceScore')})")
    funnel["published"] = len(publish)
    funnel["quarantinePending"] = len(pending)
    return publish, pending, funnel


def load_quarantine(path: Path) -> dict:
    """data/quarantine.json, or an empty quarantine when absent."""
    if not path.exists():
        return {"schemaVersion": 1, "generatedAt": None,
                "note": QUARANTINE_NOTE, "entries": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("entries", [])
    return data


QUARANTINE_NOTE = (
    "Uncertain new crawl entries awaiting verification (Timo "
    "2026-12-31: check first, then live). Not shown in the app. "
    "Promote/reject with backend/promote_quarantine.py after "
    "checking each entry against its source.")


def quarantine_document(entries: list[dict],
                        generated_at: str | None = None) -> dict:
    return {"schemaVersion": 1,
            "generatedAt": generated_at or datetime.now(
                timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": QUARANTINE_NOTE,
            "entries": sorted(entries, key=lambda e: (
                e.get("quarantine", {}).get("quarantinedAt") or "",
                e.get("brand") or "", e.get("model") or ""))}


def promote_quarantine(releases_data: dict, quarantine_data: dict,
                       ids: list[str] | None = None,
                       blocked_ids: set[str] | None = None,
                       sources: list[dict] | None = None,
                       today: str | None = None
                       ) -> tuple[dict, dict, dict]:
    """Move verified quarantine entries into releases (data-only).

    ids=None promotes every pending entry; the daily check passes
    the ids it verified against their sources. Entries failing the
    quality gate stay quarantined and are reported, never silently
    dropped or published. Returns (releases, quarantine, report)."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pending = quarantine_data.get("entries", [])
    wanted = None if ids is None else set(ids)
    promote, keep, report = [], [], {"promoted": [], "skipped": {}}
    for entry in pending:
        if wanted is not None and entry.get("id") not in wanted:
            keep.append(entry)
            continue
        clean = copy.deepcopy(entry)
        clean.pop("quarantine", None)
        violations = gate_violations(clean, sources)
        if violations and (clean.get("description") or {}).get(
                "method") != "manual":
            keep.append(entry)
            report["skipped"][entry.get("id")] = violations
            continue
        clean["promotedAt"] = today
        clean["promotedBy"] = "daily-check"
        promote.append(clean)
        report["promoted"].append(entry.get("id"))
    if wanted is not None:
        for missing in sorted(wanted - {e.get("id") for e in pending}):
            report["skipped"][missing] = ["not-in-quarantine"]
    merged = merge(releases_data, promote, blocked_ids,
                   sources=sources)
    return merged, quarantine_document(keep), report


def reject_quarantine(quarantine_data: dict, ids: list[str]
                      ) -> tuple[dict, list[dict]]:
    """Remove rejected entries; returns (quarantine, rejected) so the
    caller can append the rejected ids to backend/blocklist.json
    (otherwise the next crawl would re-quarantine them)."""
    wanted = set(ids)
    keep = [e for e in quarantine_data.get("entries", [])
            if e.get("id") not in wanted]
    rejected = [e for e in quarantine_data.get("entries", [])
                if e.get("id") in wanted]
    return quarantine_document(keep), rejected


def merge(existing: dict, new_entries: list[dict],
          blocked_ids: set[str] | None = None,
          sources: list[dict] | None = None) -> dict:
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
    # Backfill eventName/eventCity (auto show) on entries that predate
    # the fields, from the stored announcement. Only when the entry's
    # release date actually aligns with the show (start-10d .. end, or
    # same month for month-precision entries): a spring launch "after
    # its Tokyo Auto Salon premiere" and a Jan-2027 delivery whose
    # premiere was at Guangzhou 2026 must not be labelled with the
    # 2027 show. Dates themselves are never changed here (editorial).
    for entry in by_id.values():
        if "eventName" in entry:
            continue
        desc = entry.get("description") or {}
        text = f"{desc.get('en', '')}. {desc.get('original', '')}"
        show = show_premiere(text)
        entry["eventName"] = None
        entry["eventCity"] = None
        if not show or not show.get("start"):
            continue
        from datetime import date as _date, timedelta as _td
        try:
            rel_start = _date.fromisoformat(entry["releaseDate"]["start"])
            show_start = _date.fromisoformat(show["start"])
            show_end = _date.fromisoformat(show["end"])
        except (KeyError, ValueError):
            continue
        aligned = show_start - _td(days=10) <= rel_start <= show_end \
            or (entry["releaseDate"].get("precision") == "month"
                and rel_start.year == show_start.year
                and rel_start.month == show_start.month)
        if aligned:
            entry["eventName"] = show["name"]
            entry["eventCity"] = show["city"]
        # Keep key order stable: eventName/eventCity after eventPhase.
        rebuilt = {}
        for key, value in entry.items():
            if key in ("eventName", "eventCity"):
                continue
            rebuilt[key] = value
            if key == "eventPhase":
                rebuilt["eventName"] = entry["eventName"]
                rebuilt["eventCity"] = entry["eventCity"]
        rebuilt.setdefault("eventName", entry["eventName"])
        rebuilt.setdefault("eventCity", entry["eventCity"])
        entry.clear()
        entry.update(rebuilt)
    # Backfill createdAt (date added) where missing; new crawl entries
    # always carry it, so this only stamps new manual entries.
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for entry in by_id.values():
        if not entry.get("createdAt"):
            entry["createdAt"] = today
    # Backfill variantKind/derivativeType on entries that predate the
    # fields, from the stored original announcement + model name.
    # Editorial values already present are never overwritten.
    for entry in by_id.values():
        if "variantKind" not in entry:
            original = (entry.get("description") or {}).get("original", "")
            kind, dtype = classify_variant(original, "",
                                           entry.get("model", ""))
            entry["variantKind"] = kind
            entry["derivativeType"] = dtype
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
        elif isinstance(entry["details"].get("price"), dict):
            # Enrich a plain stored price with approx/range stated in
            # the original announcement (amount/currency stay editorial).
            original = (entry.get("description") or {}).get("original", "")
            parsed = _price(original) if original else None
            stored = entry["details"]["price"]
            if parsed and parsed.get("currency") == stored.get("currency"):
                for key in ("approx", "amountMax"):
                    if parsed.get(key) and key not in stored:
                        stored[key] = parsed[key]
        if not entry.get("imageUrl"):
            thumb = youtube_thumbnail((entry.get("source") or {}).get("url"))
            if thumb:
                entry["imageUrl"] = thumb
                entry["imageSource"] = (entry.get("source") or {}).get("name")
        if any(k not in entry for k in
               ("imageSource", "imageCreditUrl", "imageOriginalUrl")):
            # keep key order: imageUrl, imageSource, imageCreditUrl,
            # imageOriginalUrl
            rebuilt = {}
            for key, value in entry.items():
                if key in ("imageSource", "imageCreditUrl",
                           "imageOriginalUrl"):
                    continue
                rebuilt[key] = value
                if key == "imageUrl":
                    rebuilt["imageSource"] = entry.get("imageSource")
                    rebuilt["imageCreditUrl"] = entry.get("imageCreditUrl")
                    rebuilt["imageOriginalUrl"] = entry.get(
                        "imageOriginalUrl")
            rebuilt.setdefault("imageSource", None)
            rebuilt.setdefault("imageCreditUrl", None)
            rebuilt.setdefault("imageOriginalUrl", None)
            entry.clear()
            entry.update(rebuilt)
    # Sanitation (2026-12-28): filterable junk must be dropped here,
    # never fail the whole workflow at the quality gate (manual runs
    # #9/#10 died that way: crawler+health OK, gate FAIL, no commit).
    # Editorially curated (manual description) and demo entries are
    # exempt — a human put them there. The gate then only catches
    # structural corruption (demo in live data, dup ids, bad schema).
    kept_entries = []
    for entry in by_id.values():
        desc = entry.get("description") or {}
        if entry.get("isDemo") or desc.get("method") == "manual":
            kept_entries.append(entry)
            continue
        original = desc.get("original", "")
        reason = rejection_reason(
            {"title": original[:160], "summary": original})
        model = (entry.get("model") or "").strip()
        if not reason and model.lower() == (entry.get("brand") or "").lower():
            reason = "model-is-brand"
        if not reason and re.search(
                r"\b(jutaan|million|millones)\b", model, re.IGNORECASE):
            reason = "price-as-model"
        if reason:
            print(f"  - sanitation drop {entry.get('brand')} "
                  f"{model}: {reason}")
            continue
        kept_entries.append(entry)
    deduped, merged_count = dedupe_releases(
        kept_entries,
        existing_ids={r["id"] for r in existing.get("releases", [])},
        new_ids={e["id"] for e in new_entries}, today=today)
    # Dedupe until stable so the gate's no-duplicates check can never
    # find a pair merge() itself left behind.
    for _ in range(3):
        deduped, extra = dedupe_releases(deduped, today=today)
        if not extra:
            break
        merged_count += extra
    # Final sanitation, aligned with the workflow quality gate via
    # gate_violations(): repair what is repairable (photo credit =
    # source article), drop+log per-entry junk. Manual/demo entries
    # are exempt from dropping — a human put them there — but still
    # get the credit repair. This is what keeps a junk candidate
    # from failing the whole run at the gate (2026-12-28 x2).
    # Only on a real crawl run (sources given, as main() does): unit
    # merges with minimal fixtures keep the legacy behaviour above.
    final_entries = []
    for entry in deduped if sources is not None else []:
        if entry.get("imageUrl") and not str(
                entry.get("imageCreditUrl") or "").startswith("http"):
            entry["imageCreditUrl"] = (entry.get("source") or {}).get("url")
        desc = entry.get("description") or {}
        if entry.get("isDemo") or desc.get("method") == "manual":
            final_entries.append(entry)
            continue
        violations = gate_violations(entry, sources, for_sanitation=True)
        if violations and all(v.startswith("details-contradiction")
                              for v in violations):
            # A merged twin's specs contradicting the primary original
            # (e.g. a different price): repair to the primary's own
            # extraction instead of dropping a real entry.
            highlights = (entry.get("details") or {}).get("highlights")
            entry["details"] = extract_details(
                desc.get("original", ""))
            if highlights:
                entry["details"] = {**(entry["details"] or {}),
                                    "highlights": highlights}
            print(f"  - sanitation repair {entry.get('brand')} "
                  f"{entry.get('model')}: {', '.join(violations)}")
            violations = gate_violations(entry, sources,
                                         for_sanitation=True)
        if violations:
            print(f"  - sanitation drop {entry.get('brand')} "
                  f"{entry.get('model')}: {', '.join(violations)}")
            continue
        final_entries.append(entry)
    if sources is not None:
        deduped = final_entries
    if merged_count:
        print(f"Duplicate merging: {merged_count} entr"
              f"{'y' if merged_count == 1 else 'ies'} merged into existing "
              "releases (sources collected).")
    releases = sorted(deduped, key=lambda r: (
        r["releaseDate"].get("precision") == "tba",  # TBA entries last
        r["releaseDate"]["start"], r["brand"], r["model"]))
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


# --- Exchange rates (server-side, for frontend price conversion) ----------
# The frontend only does arithmetic with these rates; fetching happens
# here once per crawl. Frankfurter serves ECB reference rates for free
# without a key. Any failure keeps the static fallback below (dated),
# so price conversion never breaks offline.
FALLBACK_RATES = {"base": "EUR", "date": "2026-12-27",
                  "source": "fallback (approx.)",
                  "rates": {"EUR": 1, "USD": 1.08, "CNY": 7.8,
                            "JPY": 170, "GBP": 0.85}}
RATES_URL = ("https://api.frankfurter.app/latest"
             "?from=EUR&to=USD,CNY,JPY,GBP")


def parse_exchange_rates(payload: dict) -> dict | None:
    """Validate a Frankfurter/ECB payload into data/rates.json shape."""
    rates = payload.get("rates") if isinstance(payload, dict) else None
    if not isinstance(rates, dict):
        return None
    out = {"EUR": 1}
    for code in ("USD", "CNY", "JPY", "GBP"):
        value = rates.get(code)
        if not isinstance(value, (int, float)) or value <= 0:
            return None
        out[code] = value
    return {"base": "EUR", "date": payload.get("date") or
            datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "source": "ECB via frankfurter.app", "rates": out}


def fetch_exchange_rates(timeout: float = 15.0) -> dict:
    try:
        req = urllib.request.Request(
            RATES_URL, headers={"User-Agent": USER_AGENT,
                                "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        parsed = parse_exchange_rates(payload)
        if parsed:
            return parsed
    except Exception as e:  # network/JSON/shape: fallback, never crash crawl
        print(f"  ! exchange rates fetch failed ({e}); using fallback")
    return copy.deepcopy(FALLBACK_RATES)



def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent.parent
    ap.add_argument("--sources", default=str(root / "backend" / "sources.json"))
    ap.add_argument("--output", default=str(root / "data" / "releases.json"))
    ap.add_argument("--state", default=str(root / "backend" / ".cache" / "state.json"))
    ap.add_argument("--blocklist", default=str(root / "backend" / "blocklist.json"))
    ap.add_argument("--quarantine", default=str(root / "data" / "quarantine.json"),
                    help="uncertain new entries awaiting verification "
                         "(not published to the app)")
    ap.add_argument("--photos", default=str(root / "assets" / "photos"),
                    help="directory for localised/resized press photos")
    ap.add_argument("--dry-run", action="store_true", help="fetch/parse but write nothing")
    args = ap.parse_args()

    sources = json.loads(Path(args.sources).read_text(encoding="utf-8"))["sources"]
    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    translate_fn = (lambda *a: None) if args.dry_run else translate.translate_text
    new_entries, state = crawl(
        sources, state, translate_fn=translate_fn,
        og_image_fn=None if args.dry_run else fetch_og_image,
        article_date_fn=None if args.dry_run else fetch_article_date)

    output_path = Path(args.output)
    existing = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() \
        else {"schemaVersion": 1, "releases": []}
    # Quarantine (Timo 2026-12-31, check first then live): uncertain
    # new entries do not reach releases.json/app; they wait in
    # data/quarantine.json for the daily check / a second source.
    # Existing live entries are grandfathered, never demoted.
    quarantine_path = Path(args.quarantine)
    quarantine_before = load_quarantine(quarantine_path)
    blocked_ids = load_blocklist(Path(args.blocklist))
    publish_entries, quarantine_entries, funnel = partition_new_entries(
        new_entries, existing.get("releases", []),
        quarantine_before.get("entries", []), blocked_ids)
    print(f"Quarantine funnel: {funnel}")
    merged = merge(existing, publish_entries, blocked_ids,
                   sources=sources)
    if not args.dry_run:
        # Backfill/retry descriptions for older entries (cached in the
        # data file; template fallbacks get a few retries across runs).
        calls = translate.enrich_descriptions(merged["releases"], sources)
        if calls:
            print(f"Description translation calls this run: {calls}")
        # Retry official press photos for photo-less launch/archive
        # entries (adapter covers + official og:image; see
        # backfill_press_photos).
        backfilled = backfill_press_photos(merged["releases"], sources)
        if backfilled:
            print(f"Press photos backfilled: {backfilled}")
        # Localise/resize official press photos into assets/photos/
        # (remote URL kept as imageOriginalUrl; failures keep remote).
        localised = localize_images(merged["releases"], Path(args.photos))
        if localised:
            print(f"Press photos localised/resized: {localised}")
        # OG share image into assets/photos/ (the workflow commits that
        # directory; og:image in index.html switches to the PNG once
        # the file is live, so platforms never cache a 404).
        if ensure_og_image(Path(args.photos),
                           root / "assets" / "logo.svg"):
            print(f"OG share image generated: assets/photos/{OG_IMAGE_NAME}")
    if not args.dry_run:
        rates = fetch_exchange_rates()
        rates_path = output_path.parent / "rates.json"
        rates_path.parent.mkdir(parents=True, exist_ok=True)
        rates_path.write_text(json.dumps(rates, indent=2) + "\n",
                              encoding="utf-8")
        print(f"Exchange rates: {rates['date']} ({rates['source']})")
    changed = merged["releases"] != existing.get("releases")
    quarantine_doc = quarantine_document(quarantine_entries,
                                         merged["generatedAt"])
    quarantine_changed = (quarantine_doc["entries"]
                          != quarantine_before.get("entries", []))
    print(f"{len(new_entries)} new entr{'y' if len(new_entries) == 1 else 'ies'} "
          f"({funnel['published']} publish, {funnel['quarantined']} "
          f"quarantined, {funnel['quarantinePending']} pending); "
          f"total {len(merged['releases'])}; changed={changed}")
    if args.dry_run:
        print("Dry run: nothing written.")
        return 0
    # Always write, even when no entry changed (2026-12-28): generatedAt
    # is the app's "data updated" date and the health check's heartbeat;
    # a successful crawl that found nothing must still move it, or a
    # healthy quiet day looks like a missed run.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    quarantine_path.write_text(
        json.dumps(quarantine_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    # Crawl status for monitoring (backend/healthcheck.py): last run,
    # entry count and feed health incl. chronic failures, committed
    # with the data so it is readable without Actions-log sign-in.
    health = state.get("feedHealth", {})
    failed = [{"label": h["label"], "status": h["status"],
               "error": h["error"],
               "consecutiveFailures": h["consecutiveFailures"],
               "lastOkAt": h["lastOkAt"]}
              for h in health.values()
              if h["status"] in ("fetch_failed", "parse_failed")]
    empty = [{"label": h["label"],
              "consecutiveEmpty": h["consecutiveEmpty"],
              "lastOkAt": h["lastOkAt"]}
             for h in health.values()
             if h["status"] in ("empty", "robots_blocked")]
    status = {
        "lastRunAt": merged["generatedAt"],
        # Completion signal: generatedAt changes on every successful
        # crawl (even a quiet one), so a watcher can detect "crawl
        # done" and, via newQuarantine/quarantinePending, whether
        # the check-then-live review has work waiting.
        "generatedAt": merged["generatedAt"],
        "entries": len(merged["releases"]),
        "newEntries": len(new_entries),
        "newPublished": funnel["published"],
        "newQuarantine": funnel["quarantined"],
        "quarantinePending": funnel["quarantinePending"],
        "quarantineIds": [e["id"] for e in quarantine_entries],
        "promotedSecondSource": funnel["promotedSecondSource"],
        "rejectedHard": funnel["rejectedHard"],
        "funnel": funnel,
        "entriesChanged": changed,
        "quarantineChanged": quarantine_changed,
        "feedsEnabled": len(health),
        "feedsOk": len(health) - len(failed) - len(empty),
        "feedsEmpty": empty,
        "feedsFailed": sorted(failed, key=lambda f: f["label"]),
        "chronicFailures": [f for f in failed
                            if f["consecutiveFailures"] >= 3],
        "chronicEmpty": [e for e in empty
                         if e["consecutiveEmpty"] >= 7],
    }
    status_path = output_path.parent / "crawl-status.json"
    status_path.write_text(json.dumps(status, indent=2,
                                      ensure_ascii=False) + "\n",
                           encoding="utf-8")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
