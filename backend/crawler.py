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


def parse_feed(xml_bytes: bytes) -> list[dict]:
    """Parse RSS 2.0 or Atom into [{title, link, summary, published}]."""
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


def looks_like_release(item: dict) -> bool:
    """Release-ish? Tightened after the first real crawl (2026-12-25):

    - A release keyword in the TITLE counts.
    - Otherwise the summary needs a strong phrase AND a stated date
      (a passing mention of "launch" in body text is not enough).
    - Price/waiting-time-dominated titles are rejected unless the title
      itself also announces a launch/debut/unveil/on-sale.
    """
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
    r"costs?|gets?|goes|coming|arrives?|feiert|kommt|startet|"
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
]


def _model_candidates(text: str) -> list[tuple[int, int, str]]:
    """(score, position, candidate) for explicit model patterns in text."""
    out = []
    for pattern, score in _MODEL_PATTERNS:
        for m in pattern.finditer(text):
            cand = m.group(0).strip()
            first = cand.split()[0].lower().strip(".")
            if first in _NON_MODEL_WORDS:
                continue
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


def crawl(sources: list[dict], state: dict, delay: float = 2.0,
          translate_fn=translate.translate_text) -> tuple[list[dict], dict]:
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
                detected = (detect_brand(item["title"], sources)
                            or detect_brand(item["summary"], sources))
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
            entry = {
                "id": f"crawl-{h[:12]}",
                "brand": brand,
                "brandCountry": brand_country,
                "model": model_from_title(item["title"], brand, item["summary"]),
                "releaseDate": release_date,
                "imageUrl": None,  # press-image rights: only add with permission/licence
                "logoUrl": None,
                "source": {"name": label, "url": item["link"]},
                "isDemo": False,
                "releaseKind": release_kind,  # world/market premiere, showcar
                "market": market,  # {code, label} for market premieres
                "details": None,  # filled in by editors / later enrichment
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


def merge(existing: dict, new_entries: list[dict],
          blocked_ids: set[str] | None = None) -> dict:
    blocked = blocked_ids or set()
    by_id = {r["id"]: r for r in existing.get("releases", [])
             if r["id"] not in blocked}
    for entry in new_entries:  # manual/demo entries are never overwritten
        if entry["id"] not in blocked:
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
    ap.add_argument("--blocklist", default=str(root / "backend" / "blocklist.json"))
    ap.add_argument("--dry-run", action="store_true", help="fetch/parse but write nothing")
    args = ap.parse_args()

    sources = json.loads(Path(args.sources).read_text(encoding="utf-8"))["sources"]
    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    translate_fn = (lambda *a: None) if args.dry_run else translate.translate_text
    new_entries, state = crawl(sources, state, translate_fn=translate_fn)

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
