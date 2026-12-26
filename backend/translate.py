#!/usr/bin/env python3
"""Server-side description translation for Car World Radar.

The frontend stays dumb: descriptions are translated once, here in the
daily crawler, and stored in data/releases.json as
    description: {en, de, original, sourceLang, method}
so the app simply renders the selected UI language. No browser calls,
no user-triggered translation, nothing re-translated (the stored text
is the cache).

Provider chain (all free, stdlib only):
1. MyMemory free API (api.mymemory.translated.net) — no key needed.
   Anonymous quota is small (~1,000 words/day/IP); set the env var
   CWR_TRANSLATE_EMAIL to a contact e-mail to raise it (~10,000/day).
   Only new entries are translated, input truncated to ~450 chars,
   so a normal daily run needs a handful of calls at most.
2. LibreTranslate, if CWR_LIBRETRANSLATE_URL points at an instance
   (self-hosted or public). Public instances proved unreliable /
   key-gated when tested 2026-12-26, hence opt-in only.
3. Structured template fallback in EN+DE built from extracted fields
   (brand, model, date label, release kind/market, type/drivetrain).
   A foreign-language text is never left as the main description.

Entries whose description fell back to the template are retried on
later runs (max 3 attempts, capped per run), e.g. when the daily
MyMemory quota was exhausted.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "CarWorldRadar/0.1 (release-date aggregator; contact via repo issues)"
MAX_INPUT_CHARS = 450     # per translation call (free-tier friendly)
MAX_DESC_CHARS = 500      # stored EN/DE description
MAX_ORIGINAL_CHARS = 900  # stored original announcement excerpt
MAX_ATTEMPTS = 3          # template-fallback retries across runs
MAX_PER_RUN = 24          # translation calls per crawler run, hard cap

# Feed boilerplate that must not end up in descriptions.
_BOILERPLATE = [
    re.compile(r"\s*Read the full article on.*$", re.I | re.S),
    re.compile(r"\s*The post .*? appeared first on .*?$", re.I | re.S),
    re.compile(r"\s*\[…\].*$", re.S),
    re.compile(r"\s*\[...\].*$", re.S),
    re.compile(r"[\s.…]*\bmore…\s*$", re.I),
    re.compile(r"\s*read on\s*$", re.I),
    re.compile(r"^\s*GaadiWaadi\s*-\s*", re.I),
]


def clean_text(text: str, limit: int = MAX_ORIGINAL_CHARS) -> str:
    """Normalise a feed title+summary excerpt: strip boilerplate and
    whitespace, truncate at a sentence/word boundary."""
    t = re.sub(r"\s+", " ", text or "").strip()
    for pattern in _BOILERPLATE:
        t = pattern.sub("", t).strip()
    if len(t) > limit:
        cut = t[:limit]
        # Prefer ending on a sentence, else on a word.
        sentence = max(cut.rfind(". "), cut.rfind("。"), cut.rfind("! "),
                       cut.rfind("? "))
        t = (cut[:sentence + 1] if sentence > limit * 0.5
             else cut.rsplit(" ", 1)[0]).strip()
        if t and t[-1] not in ".!?。":
            t += "…"
    return t


def detect_language(text: str, hint: str | None = None) -> str:
    """Source language: the feed's registered language wins; otherwise
    script detection (Hangul/Kana/Han/Cyrillic/Greek/Thai/Hebrew/Arabic),
    else English (most OEM press feeds are EN)."""
    if hint:
        return hint.lower().split("-")[0]
    counts = {"ko": 0, "ja": 0, "zh": 0, "ru": 0, "el": 0, "th": 0,
              "he": 0, "ar": 0}
    for ch in text or "":
        o = ord(ch)
        if 0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF:
            counts["ko"] += 1
        elif 0x3040 <= o <= 0x30FF:
            counts["ja"] += 1
        elif 0x4E00 <= o <= 0x9FFF:
            counts["zh"] += 1
        elif 0x0400 <= o <= 0x04FF:
            counts["ru"] += 1
        elif 0x0370 <= o <= 0x03FF:
            counts["el"] += 1
        elif 0x0E00 <= o <= 0x0E7F:
            counts["th"] += 1
        elif 0x0590 <= o <= 0x05FF:
            counts["he"] += 1
        elif 0x0600 <= o <= 0x06FF:
            counts["ar"] += 1
    best = max(counts, key=counts.get)
    # Kana proves Japanese even though Kanji also appear; Hangul proves KO.
    if counts["ja"] >= 3:
        return "ja"
    if counts[best] >= 3:
        return best
    return "en"


# --- Template fallback -----------------------------------------------------
_KIND_TEXT = {
    "world_premiere": {"en": "world premiere", "de": "Weltpremiere"},
    "market_premiere": {"en": "market premiere", "de": "Marktpremiere"},
    "showcar": {"en": "show car", "de": "Showcar"},
}
# A few vehicle/drivetrain words for the template (details are stored in EN).
_DETAIL_DE = {
    "SUV": "SUV", "Sedan": "Limousine", "Hatchback": "Kompaktwagen",
    "Coupé": "Coupé", "Convertible": "Cabrio", "Estate / Wagon": "Kombi",
    "Pickup": "Pickup", "Van": "Van", "MPV": "Van", "Coupe": "Coupé",
    "Wagon": "Kombi", "Supercar": "Supersportwagen",
    "Sports car": "Sportwagen", "Crossover": "Crossover",
    "BEV": "Elektroantrieb (BEV)", "PHEV": "Plug-in-Hybrid (PHEV)",
    "HEV": "Hybridantrieb (HEV)", "REEV": "Range-Extender-EV (REEV)",
    "ICE": "Verbrenner (ICE)", "FCEV": "Brennstoffzelle (FCEV)",
    "Electric (BEV)": "Elektroantrieb (BEV)",
    "Petrol (ICE)": "Benziner (ICE)", "Diesel (ICE)": "Diesel (ICE)",
    "Hybrid (HEV)": "Hybridantrieb (HEV)",
    "Plug-in hybrid (PHEV)": "Plug-in-Hybrid (PHEV)",
    "Range-extended EV (REEV)": "Range-Extender-EV (REEV)",
}


def template_description(entry: dict, lang: str) -> str:
    """Structured EN/DE description from extracted fields only — used
    when no translation is available, so the UI language is honoured
    even then. Never invents facts beyond the entry's own fields."""
    brand, model = entry.get("brand", ""), entry.get("model", "")
    label = (entry.get("releaseDate") or {}).get("label", "")
    kind = _KIND_TEXT.get(entry.get("releaseKind") or "", {}).get(lang)
    market = (entry.get("market") or {}).get("label")
    details = entry.get("details") or {}
    vtype = details.get("vehicleType")
    drive = details.get("drivetrain")
    if lang == "de":
        vtype = _DETAIL_DE.get(vtype, vtype)
        if drive:  # codes, possibly combined: "BEV + PHEV"
            drive = " + ".join(_DETAIL_DE.get(part.strip(), part.strip())
                                for part in drive.split("+"))
    specs = ", ".join(x for x in (vtype, drive) if x)
    if lang == "de":
        text = f"{brand} {model}"
        if specs:
            text += f" ({specs})"
        if kind and market and entry.get("releaseKind") == "market_premiere":
            text += f" – {kind} in {market}"
        elif kind:
            text += f" – {kind}"
        if label:
            text += f", angekündigt für {label}"
        text += ". Weitere Details sind noch nicht bekannt."
        if entry.get("isDemo"):
            text += " (Demo-Eintrag.)"
    else:
        text = f"{brand} {model}"
        if specs:
            text += f" ({specs})"
        if kind and market and entry.get("releaseKind") == "market_premiere":
            text += f" — {kind} in {market}"
        elif kind:
            text += f" — {kind}"
        if label:
            text += f", announced for {label}"
        text += ". No further details are known yet."
        if entry.get("isDemo"):
            text += " (Demo entry.)"
    return text


# --- Providers -------------------------------------------------------------
def _mymemory(text: str, src: str, dst: str, opener) -> str | None:
    params = {"q": text, "langpair": f"{src}|{dst}"}
    email = os.environ.get("CWR_TRANSLATE_EMAIL")
    if email:
        params["de"] = email  # raises the free daily quota
    url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener(req, timeout=20) as resp:
        data = json.load(resp)
    if str(data.get("responseStatus")) != "200":
        return None
    translated = (data.get("responseData") or {}).get("translatedText", "").strip()
    # Quota/usage warnings come back as pseudo-translations — reject them.
    if not translated or "MYMEMORY WARNING" in translated.upper() \
            or "QUERY LENGTH LIMIT" in translated.upper():
        return None
    return translated


def _libretranslate(text: str, src: str, dst: str, opener) -> str | None:
    base = os.environ.get("CWR_LIBRETRANSLATE_URL", "").rstrip("/")
    if not base:
        return None
    body = json.dumps({"q": text, "source": src, "target": dst,
                       "format": "text"}).encode()
    req = urllib.request.Request(base + "/translate", data=body, headers={
        "User-Agent": USER_AGENT, "Content-Type": "application/json"})
    with opener(req, timeout=20) as resp:
        data = json.load(resp)
    translated = (data.get("translatedText") or "").strip()
    return translated or None


def translate_text(text: str, src: str, dst: str,
                   opener=urllib.request.urlopen) -> str | None:
    """One short text src->dst via the free provider chain; None on any
    failure (quota, network, unsupported pair) — caller falls back."""
    if not text or src == dst:
        return text or None
    snippet = clean_text(text, MAX_INPUT_CHARS)
    for provider in (_mymemory, _libretranslate):
        try:
            result = provider(snippet, src, dst, opener)
        except Exception:
            result = None
        if result:
            return clean_text(result, MAX_DESC_CHARS)
    return None


# --- Description building / enrichment -------------------------------------
def build_description(entry: dict, original: str, source_lang: str,
                      translate_fn=translate_text) -> dict:
    """{en, de, original, sourceLang, method} for one entry.

    Source language EN/DE is used as-is (cleaned); the other language is
    translated. Any language that cannot be translated gets the template.
    """
    original = clean_text(original)
    en = de = None
    method = "template"
    if source_lang == "en":
        en = clean_text(original, MAX_DESC_CHARS)
        de = translate_fn(en, "en", "de")
        method = "source+mymemory" if de else "source+template"
    elif source_lang == "de":
        de = clean_text(original, MAX_DESC_CHARS)
        en = translate_fn(de, "de", "en")
        method = "source+mymemory" if en else "source+template"
    else:
        en = translate_fn(original, source_lang, "en")
        de = translate_fn(original, source_lang, "de")
        method = "mymemory" if (en and de) else "template"
    return {
        "en": en or template_description(entry, "en"),
        "de": de or template_description(entry, "de"),
        "original": original,
        "sourceLang": source_lang,
        "method": method,
    }


def _source_language(entry: dict, sources: list[dict]) -> str:
    """Registered feed language for the entry's source, else detection."""
    name = (entry.get("source") or {}).get("name")
    for source in sources:
        if name and name in (source.get("name"), source.get("brand")) \
                and source.get("language"):
            return source["language"]
    original = (entry.get("description") or {}).get("original") \
        or (entry.get("releaseDate") or {}).get("originalText", "")
    return detect_language(original)


def enrich_descriptions(entries: list[dict], sources: list[dict],
                        translate_fn=translate_text,
                        delay: float = 1.0) -> int:
    """Fill/refresh descriptions in place. Only entries without one, or
    template fallbacks with attempts left, cost translation calls —
    stored descriptions are the cache. Returns calls made (approx.)."""
    calls = 0
    for entry in entries:
        desc = entry.get("description") or {}
        if desc.get("en") and desc.get("de") and desc.get("method") != "template":
            continue  # cached; never re-translate
        if desc.get("method") == "template" \
                and desc.get("attempts", 0) >= MAX_ATTEMPTS:
            continue
        if calls >= MAX_PER_RUN:
            break
        original = desc.get("original") \
            or (entry.get("releaseDate") or {}).get("originalText", "")
        if entry.get("isDemo") or not original:
            # Demo entries have no announcement text: template in both
            # languages, original = the short announced date phrase.
            entry["description"] = {
                "en": template_description(entry, "en"),
                "de": template_description(entry, "de"),
                "original": clean_text(original),
                "sourceLang": "en",
                "method": "template",
                "attempts": MAX_ATTEMPTS,  # nothing to translate, ever
            }
            continue
        source_lang = desc.get("sourceLang") or _source_language(entry, sources)
        needed = 1 if source_lang in ("en", "de") else 2
        if calls + needed > MAX_PER_RUN:
            break
        new_desc = build_description(entry, original, source_lang, translate_fn)
        calls += needed
        if new_desc["method"] == "template":
            new_desc["attempts"] = desc.get("attempts", 0) + 1
        entry["description"] = new_desc
        if delay:
            time.sleep(delay)  # polite pacing toward the free API
    return calls
