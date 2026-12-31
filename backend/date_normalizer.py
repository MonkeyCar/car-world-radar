"""Deterministic date normalization for car-release announcements.

Languages: EN + DE (original), ES/FR/IT/PT/NL/PL/TR month, season,
quarter, half-year and early/mid/late phrases, ZH/JA/KO numeric dates
(2027年9月15日, 2027년 9월), basic VI/ID/TH dates, and AR/FA dates
(Arabic + Levantine Gregorian month names, Persian Jalali months/years
1405 = 2026/27, Hijri months/years 1448 = 2026/27, ar/fa seasons,
quarters and halves; Arabic-Indic/Persian digits normalised).
Accentless spellings are accepted where unambiguous (feeds often strip
diacritics).

Zero-cost, zero-token first line of defence: vague statements such as
"Sommer 2026", "September 2027", "Q3 2027" or "Ende 2027" are turned into a
uniform structure:

    {"start": "2027-09-01", "end": "2027-09-30", "precision": "month",
     "label": "September 2027", "originalText": "September 2027"}

`precision` is one of: day, month, season, quarter, half, part_of_year, year.
Labels are always English. Only snippets this parser cannot resolve may go
to the optional LLM fallback (see llm_fallback.py), disabled by default.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

MONTHS = {
    # EN + DE (original)
    "january": 1, "januar": 1, "jan": 1,
    "february": 2, "februar": 2, "feb": 2,
    "march": 3, "märz": 3, "maerz": 3, "mar": 3, "mär": 3,
    "april": 4, "apr": 4,
    "may": 5, "mai": 5,
    "june": 6, "juni": 6, "jun": 6,
    "july": 7, "juli": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oktober": 10, "oct": 10, "okt": 10,
    "november": 11, "nov": 11,
    "december": 12, "dezember": 12, "dec": 12, "dez": 12,
    # ES
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5,
    "junio": 6, "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9,
    "octubre": 10, "noviembre": 11, "diciembre": 12,
    # FR
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4,
    "juin": 6, "juillet": 7, "août": 8, "aout": 8, "septembre": 9,
    "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
    # IT (agosto/novembre already above)
    "gennaio": 1, "febbraio": 2, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "settembre": 9, "ottobre": 10, "dicembre": 12,
    # PT (abril/agosto already above)
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "maio": 5,
    "junho": 6, "julho": 7, "setembro": 9, "outubro": 10, "novembro": 11,
    "dezembro": 12,
    # NL (april/september/november/december already above; juni/juli = DE)
    "januari": 1, "februari": 2, "maart": 3, "mei": 5, "augustus": 8,
    # PL (nominative + genitive/locative forms used with dates,
    # e.g. "15 września 2027", "we wrześniu 2027"; accentless variants too)
    "styczeń": 1, "stycznia": 1, "styczniu": 1, "styczen": 1,
    "luty": 2, "lutego": 2, "lutym": 2,
    "marzec": 3, "marca": 3, "marcu": 3,
    "kwiecień": 4, "kwietnia": 4, "kwietniu": 4, "kwiecien": 4,
    "maj": 5, "maja": 5, "maju": 5,
    "czerwiec": 6, "czerwca": 6, "czerwcu": 6,
    "lipiec": 7, "lipca": 7, "lipcu": 7,
    "sierpień": 8, "sierpnia": 8, "sierpniu": 8, "sierpien": 8,
    "wrzesień": 9, "września": 9, "wrześniu": 9, "wrzesien": 9,
    "październik": 10, "października": 10, "październiku": 10,
    "pazdziernik": 10,
    "listopad": 11, "listopada": 11, "listopadzie": 11,
    "grudzień": 12, "grudnia": 12, "grudniu": 12, "grudzien": 12,
    # TR (+ accentless)
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4,
    "mayıs": 5, "mayis": 5, "haziran": 6, "temmuz": 7,
    "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9, "ekim": 10,
    "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12,
    # ID (januari/februari/april/mei/juni/juli/agustus/september/oktober/
    # november already above via NL/EN)
    "maret": 3, "desember": 12,
    # AR Gregorian month names (keys in normalised script: ي->ی, ك->ک,
    # أ/إ/آ->ا, ة->ه — see _normalize_arabic_script) + Levantine names
    # (كانون الثاني = January ... كانون الأول = December).
    "ینایر": 1, "فبرایر": 2, "مارس": 3, "ابریل": 4, "مایو": 5,
    "یونیو": 6, "یولیو": 7, "اغسطس": 8, "سبتمبر": 9, "اکتوبر": 10,
    "نوفمبر": 11, "دیسمبر": 12,
    "کانون الثانی": 1, "شباط": 2, "اذار": 3, "نیسان": 4, "ایار": 5,
    "حزیران": 6, "تموز": 7, "اب": 8, "ایلول": 9, "تشرین الاول": 10,
    "تشرین الثانی": 11, "کانون الاول": 12,
}
MONTH_NAMES_EN = ["", "January", "February", "March", "April", "May", "June",
                  "July", "August", "September", "October", "November", "December"]
SEASONS = {
    "spring": ("Spring", 3, 5), "frühling": ("Spring", 3, 5), "frühjahr": ("Spring", 3, 5),
    "fruehling": ("Spring", 3, 5), "fruehjahr": ("Spring", 3, 5),
    "summer": ("Summer", 6, 8), "sommer": ("Summer", 6, 8),
    "autumn": ("Autumn", 9, 11), "fall": ("Autumn", 9, 11), "herbst": ("Autumn", 9, 11),
    "winter": ("Winter", 12, 2),  # wraps into the next year
    # ES / FR / IT / PT (primavera, inverno shared)
    "primavera": ("Spring", 3, 5), "printemps": ("Spring", 3, 5),
    "verano": ("Summer", 6, 8), "été": ("Summer", 6, 8), "ete": ("Summer", 6, 8),
    "estate": ("Summer", 6, 8), "verão": ("Summer", 6, 8), "verao": ("Summer", 6, 8),
    "otoño": ("Autumn", 9, 11), "otono": ("Autumn", 9, 11),
    "automne": ("Autumn", 9, 11), "autunno": ("Autumn", 9, 11),
    "outono": ("Autumn", 9, 11),
    "invierno": ("Winter", 12, 2), "hiver": ("Winter", 12, 2),
    "inverno": ("Winter", 12, 2),
    # NL
    "lente": ("Spring", 3, 5), "voorjaar": ("Spring", 3, 5),
    "zomer": ("Summer", 6, 8), "najaar": ("Autumn", 9, 11),
    # PL (incl. instrumental: "latem 2027", "wiosną 2027")
    "wiosna": ("Spring", 3, 5), "wiosną": ("Spring", 3, 5), "wiosnę": ("Spring", 3, 5),
    "lato": ("Summer", 6, 8), "latem": ("Summer", 6, 8),
    "jesień": ("Autumn", 9, 11), "jesien": ("Autumn", 9, 11),
    "jesienią": ("Autumn", 9, 11),
    "zima": ("Winter", 12, 2), "zimą": ("Winter", 12, 2),
    # TR
    "ilkbahar": ("Spring", 3, 5), "bahar": ("Spring", 3, 5),
    "yaz": ("Summer", 6, 8),
    "sonbahar": ("Autumn", 9, 11), "güz": ("Autumn", 9, 11), "guz": ("Autumn", 9, 11),
    "kış": ("Winter", 12, 2), "kis": ("Winter", 12, 2),
    # ID / VI (two-word season names)
    "musim semi": ("Spring", 3, 5), "musim panas": ("Summer", 6, 8),
    "musim gugur": ("Autumn", 9, 11), "musim dingin": ("Winter", 12, 2),
    "mùa xuân": ("Spring", 3, 5), "mùa hè": ("Summer", 6, 8),
    "mùa thu": ("Autumn", 9, 11), "mùa đông": ("Winter", 12, 2),
    # AR (normalised script) / FA seasons
    "الربیع": ("Spring", 3, 5), "الصیف": ("Summer", 6, 8),
    "الخریف": ("Autumn", 9, 11), "الشتاء": ("Winter", 12, 2),
    "ربیع": ("Spring", 3, 5), "صیف": ("Summer", 6, 8),
    "خریف": ("Autumn", 9, 11), "شتاء": ("Winter", 12, 2),
    "بهار": ("Spring", 3, 5), "تابستان": ("Summer", 6, 8),
    "پاییز": ("Autumn", 9, 11), "زمستان": ("Winter", 12, 2),
}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4,
            "erste": 1, "ersten": 1, "erstes": 1, "erstem": 1,
            "zweite": 2, "zweiten": 2, "zweites": 2, "zweitem": 2,
            "dritte": 3, "dritten": 3, "drittes": 3, "drittem": 3,
            "vierte": 4, "vierten": 4, "viertes": 4, "viertem": 4,
            # ES / PT (segundo/segunda, quarto/quarta shared)
            "primer": 1, "primero": 1, "primera": 1, "primeiro": 1, "primeira": 1,
            "segundo": 2, "segunda": 2,
            "tercer": 3, "tercero": 3, "tercera": 3, "terceiro": 3, "terceira": 3,
            "cuarto": 4, "cuarta": 4, "quarto": 4, "quarta": 4,
            # FR (second already above)
            "premier": 1, "première": 1, "premiere": 1, "seconde": 2,
            "deuxième": 2, "deuxieme": 2, "troisième": 3, "troisieme": 3,
            "quatrième": 4, "quatrieme": 4,
            # IT
            "primo": 1, "prima": 1, "secondo": 2, "seconda": 2,
            "terzo": 3, "terza": 3,
            # NL
            "eerste": 1, "tweede": 2, "derde": 3, "vierde": 4,
            # PL (incl. locative: "w trzecim kwartale", "w pierwszej połowie")
            "pierwszy": 1, "pierwsza": 1, "pierwsze": 1, "pierwszym": 1, "pierwszej": 1,
            "drugi": 2, "druga": 2, "drugie": 2, "drugim": 2, "drugiej": 2,
            "trzeci": 3, "trzecia": 3, "trzecie": 3, "trzecim": 3,
            "czwarty": 4, "czwarta": 4, "czwarte": 4, "czwartym": 4,
            # TR (ilk = first, common for halves)
            "birinci": 1, "ilk": 1, "ikinci": 2,
            "üçüncü": 3, "ucuncu": 3, "dördüncü": 4, "dorduncu": 4,
            # ID (noun-first: "kuartal ketiga", "semester kedua")
            "pertama": 1, "kedua": 2, "ketiga": 3, "keempat": 4}
_YEAR = r"(20\d{2})"
_MONTH_RE = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
# Connector between a period word and the year: "verano de 2027",
# "secondo semestre del 2027", "tweede helft van 2027", "summer of 2027".
_CONN = r"(?:\s+(?:of|de|del|di|della|do|da|van|von|năm))?"
_QUARTER_NOUNS = (r"(?:quarter|quartal|trimestre|kwartaal|kwartał|kwartal|"
                  r"kwartale|kwartału|çeyrek|ceyrek|çeyreği)")
_HALF_NOUNS = (r"(?:half|jahreshälfte|halbjahr|hälfte|haelfte|semestre|mitad|"
               r"metà|metade|moitié|moitie|helft|halfjaar|połowa|polowa|"
               r"połowie|polowie|półrocze|polrocze|półroczu|yarı|yari|yarısı)")
_ORD_RE = "(" + "|".join(sorted(ORDINALS, key=len, reverse=True)) + ")"


def _result(start: date, end: date, precision: str, label: str, original: str) -> dict:
    return {"start": start.isoformat(), "end": end.isoformat(), "precision": precision,
            "label": label, "originalText": original.strip()}


def _month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _period(year: int, first_m: int, last_m: int, precision: str,
            label: str, original: str) -> dict:
    start, _ = _month_range(year, first_m)
    _, end = _month_range(year + 1 if last_m < first_m else year, last_m)
    return _result(start, end, precision, label, original)


_CN_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}


def _cn_number(text: str) -> int | None:
    """Chinese numeral 1-31: 九=9, 十=10, 十五=15, 二十一=21."""
    if text in _CN_DIGITS:
        return _CN_DIGITS[text]
    if "十" in text:
        tens, _, ones = text.partition("十")
        return (_CN_DIGITS.get(tens, 1) if tens else 1) * 10 \
            + (_CN_DIGITS.get(ones, 0) if ones else 0)
    return None


# Arabic-script normalisation: Saudi/Egyptian feeds write ي/ك/ة, Persian
# feeds ی/ک/ه, both mix Arabic-Indic (٢٠٢٧) and Persian (۲۰۲۷) digits,
# ZWNJ (فولکس‌واگن) and optional diacritics. Fold everything to one form
# (Persian ی/ک, ه, bare ا, Latin digits, ZWNJ -> space) so one keyword /
# alias / month table serves ar and fa. crawler.py has the same fold.
_ARABIC_FOLD = str.maketrans({
    "ي": "ی", "ك": "ک", "ة": "ه", "ى": "ی", "ؤ": "و", "ئ": "ی",
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "‌": " ", "ـ": "",  # ZWNJ -> space, tatweel dropped
    **{chr(0x660 + i): str(i) for i in range(10)},   # ٠١٢٣٤٥٦٧٨٩
    **{chr(0x6F0 + i): str(i) for i in range(10)},   # ۰۱۲۳۴۵۶۷۸۹
})
_ARABIC_DIACRITICS = re.compile(r"[ً-ٰٟ]")


def normalize_arabic_script(text: str) -> str:
    return _ARABIC_DIACRITICS.sub("", (text or "").translate(_ARABIC_FOLD))


# Persian Jalali months (فروردین = month 1, starts ~21 March). Iranian
# headlines date launches in Jalali years: آذر ۱۴۰۵ = Nov/Dec 2026,
# نیمه دوم ۱۴۰۶ = second half of 1406 SH (Sep 2027 - Mar 2028).
_JALALI_MONTHS = {"فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4,
                  "مرداد": 5, "شهریور": 6, "مهر": 7, "ابان": 8,
                  "اذر": 9, "دی": 10, "بهمن": 11, "اسفند": 12}
# Hijri months (محرم = month 1); Saudi official dates may be Hijri:
# رجب ١٤٤٨ ≈ Dec 2026/Jan 2027. Tabular conversion, month precision.
_HIJRI_MONTHS = {"محرم": 1, "صفر": 2, "ربیع الاول": 3, "ربیع الاخر": 4,
                 "ربیع الثانی": 4, "جمادی الاولی": 5, "جمادی الاخره": 6,
                 "جمادی الثانیه": 6, "رجب": 7, "شعبان": 8, "رمضان": 9,
                 "شوال": 10, "ذو القعده": 11, "ذو الحجه": 12}
_AR_FA_ORDINALS = {"الاول": 1, "الاولی": 1, "اول": 1, "الثانی": 2,
                   "الثانیه": 2, "دوم": 2, "الثالث": 3, "الثالثه": 3,
                   "سوم": 3, "الرابع": 4, "الرابعه": 4, "چهارم": 4}
_AR_FA_ORD_RE = "(" + "|".join(sorted(_AR_FA_ORDINALS, key=len,
                                      reverse=True)) + ")"


# Jalali leap-year breakpoints (standard arithmetic Persian calendar).
_JALALI_BREAKS = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210,
                  1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178]


def _jalali_to_gregorian(jy: int, jm: int, jd: int) -> date:
    """Jalali (Persian) date -> Gregorian via Julian day number.
    1 Farvardin 1405 = 21 March 2026, 1 Azar 1405 = 22 November 2026."""
    def div(a: int, b: int) -> int:
        return int(a / b) if a * b >= 0 else -int(-a / b)

    def mod(a: int, b: int) -> int:
        return a - div(a, b) * b

    gy = jy + 621
    leap_j = -14
    jp = _JALALI_BREAKS[0]
    jump = 0
    for jm_break in _JALALI_BREAKS[1:]:
        jump = jm_break - jp
        if jy < jm_break:
            break
        leap_j += div(jump, 33) * 8 + div(mod(jump, 33), 4)
        jp = jm_break
    n = jy - jp
    leap_j += div(n, 33) * 8 + div(mod(n, 33) + 3, 4)
    if mod(jump, 33) == 4 and jump - n == 4:
        leap_j += 1
    leap_g = div(gy, 4) - div((div(gy, 100) + 1) * 3, 4) - 150
    march = 20 + leap_j - leap_g  # Farvardin 1 = March `march` of gy

    def g2d(y: int, m: int, d: int) -> int:  # Gregorian -> Julian day no.
        return (div((y + div(m - 8, 6) + 100100) * 1461, 4)
                + div(153 * mod(m + 9, 12) + 2, 5) + d - 34840408
                - div(div(y + 100100 + div(m - 8, 6), 100) * 3, 4) + 752)

    jdn = (g2d(gy, 3, march) + (jm - 1) * 31
           - div(jm, 7) * (jm - 7) + jd - 1)
    return date.fromordinal(jdn - 1721425)


def _jalali_month_range(jy: int, jm: int) -> tuple[date, date]:
    start = _jalali_to_gregorian(jy, jm, 1)
    nxt = _jalali_to_gregorian(jy + (jm == 12), jm % 12 + 1, 1)
    return start, nxt - _ONE_DAY


def _hijri_month_range(hy: int, hm: int) -> tuple[date, date]:
    """Tabular Islamic calendar month -> Gregorian range (±1 day vs the
    observed calendar; entries carry month precision)."""
    def jd(y: int, m: int) -> int:
        return (1 + (59 * (m - 1) + 1) // 2 + (y - 1) * 354
                + (3 + 11 * y) // 30 + 1948439)
    start = date.fromordinal(jd(hy, hm) - 1721425)
    end = date.fromordinal(jd(hy + (hm == 12), hm % 12 + 1) - 1721426)
    return start, end


_ONE_DAY = timedelta(days=1)


def _arabic_persian_date(s: str, original: str) -> dict | None:
    """AR/FA period phrases on normalised text: Jalali/Hijri month+year,
    ar/fa quarters and halves (Gregorian or Jalali year), early/mid/late.
    Gregorian Arabic month names live in MONTHS and parse generically."""
    # Jalali month: آذر ۱۴۰۵ / در مهر ماه ۱۴۰۶ (ماه = month, optional)
    jalali = "(" + "|".join(sorted(_JALALI_MONTHS, key=len,
                                   reverse=True)) + ")"
    m = re.search(rf"(?<![\w]){jalali}\s+(?:ماه\s+)?(14\d{{2}})(?!\d)", s)
    if m:
        start, end = _jalali_month_range(int(m.group(2)),
                                         _JALALI_MONTHS[m.group(1)])
        return _result(start, end, "month",
                       f"{MONTH_NAMES_EN[start.month]} {start.year}",
                       original)
    # Hijri month: رجب ١٤٤٨ هـ / رمضان 1448
    hijri = "(" + "|".join(sorted(_HIJRI_MONTHS, key=len,
                                  reverse=True)) + ")"
    m = re.search(rf"(?<![\w]){hijri}\s+(14[3-9]\d)(?!\d)", s)
    if m:
        start, end = _hijri_month_range(int(m.group(2)),
                                        _HIJRI_MONTHS[m.group(1)])
        return _result(start, end, "month",
                       f"{MONTH_NAMES_EN[start.month]} {start.year}",
                       original)
    # Quarter: الربع الأول من عام 2027 (ar, Gregorian) /
    # سه ماهه سوم ۱۴۰۶ (fa, Jalali year -> converted quarter range)
    m = re.search(rf"الربع\s+{_AR_FA_ORD_RE}\s+(?:من\s+(?:عام\s+)?)?"
                  rf"{_YEAR}(?!\d)", s)
    if m:
        q, y = _AR_FA_ORDINALS[m.group(1)], int(m.group(2))
        return _period(y, (q - 1) * 3 + 1, q * 3, "quarter",
                       f"Q{q} {y}", original)
    m = re.search(rf"سه\s*ماهه\s+{_AR_FA_ORD_RE}\s+(?:سال\s+)?(14\d{{2}})"
                  rf"(?!\d)", s)
    if m:
        q, jy = _AR_FA_ORDINALS[m.group(1)], int(m.group(2))
        start, _ = _jalali_month_range(jy, (q - 1) * 3 + 1)
        _, end = _jalali_month_range(jy, q * 3)
        return _result(start, end, "quarter",
                       f"Q{q} {start.year}", original)
    # Half: النصف الثاني من 2027 (ar) / نیمه دوم سال ۱۴۰۶ (fa, Jalali)
    m = re.search(rf"النصف\s+{_AR_FA_ORD_RE}\s+(?:من\s+(?:عام\s+)?)?"
                  rf"{_YEAR}(?!\d)", s)
    if m and _AR_FA_ORDINALS[m.group(1)] in (1, 2):
        h, y = _AR_FA_ORDINALS[m.group(1)], int(m.group(2))
        return _period(y, 1 if h == 1 else 7, 6 if h == 1 else 12,
                       "half", f"H{h} {y}", original)
    m = re.search(rf"نیمه\s+{_AR_FA_ORD_RE}\s+(?:سال\s+)?(14\d{{2}})(?!\d)",
                  s)
    if m and _AR_FA_ORDINALS[m.group(1)] in (1, 2):
        h, jy = _AR_FA_ORDINALS[m.group(1)], int(m.group(2))
        start, _ = _jalali_month_range(jy, 1 if h == 1 else 7)
        _, end = _jalali_month_range(jy, 6 if h == 1 else 12)
        return _result(start, end, "half", f"H{h} {start.year}", original)
    # Early/mid/late: بداية/منتصف/نهاية عام 2027 (ar),
    # ابتدای/اواسط/پایان سال ۱۴۰۶ (fa, Jalali year -> Gregorian range)
    parts = {"بدایه": ("Early", 1, 3), "اوایل": ("Early", 1, 3),
             "منتصف": ("Mid", 5, 8), "اواسط": ("Mid", 5, 8),
             "نهایه": ("Late", 10, 12), "اواخر": ("Late", 10, 12)}
    part_re = "(" + "|".join(sorted(parts, key=len, reverse=True)) + ")"
    m = re.search(rf"(?<![\w]){part_re}\s+(?:عام\s+)?{_YEAR}(?!\d)", s)
    if m:
        label, first_m, last_m = parts[m.group(1)]
        y = int(m.group(2))
        return _period(y, first_m, last_m, "part_of_year",
                       f"{label} {y}", original)
    fa_parts = {"ابتدای": ("Early", 1, 3), "اوایل": ("Early", 1, 3),
                "اواسط": ("Mid", 5, 8), "پایان": ("Late", 10, 12),
                "اواخر": ("Late", 10, 12)}
    fa_part_re = "(" + "|".join(sorted(fa_parts, key=len,
                                       reverse=True)) + ")"
    m = re.search(rf"(?<![\w]){fa_part_re}\s+(?:سال\s+)?(14\d{{2}})(?!\d)",
                  s)
    if m:
        label, first_m, last_m = fa_parts[m.group(1)]
        jy = int(m.group(2))
        start, _ = _jalali_month_range(jy, first_m)
        _, end = _jalali_month_range(jy, last_m)
        return _result(start, end, "part_of_year",
                       f"{label} {start.year}", original)
    # Bare Jalali year in launch context: عرضه در سال ۱۴۰۶ / تا پایان ۱۴۰۶
    # handled above; "در سال ۱۴۰۶ عرضه می شود" -> Jalali year range.
    m = re.search(r"(?:عرضه|رونمایی|معرفی|تحویل)[^.]{0,40}?"
                  r"(?:سال\s+)?(14\d{2})(?!\d)", s) or \
        re.search(r"(?:سال\s+)(14\d{2})(?!\d)[^.]{0,40}?"
                  r"(?:عرضه|رونمایی|معرفی|تحویل)", s)
    if m:
        jy = int(m.group(1))
        start, _ = _jalali_month_range(jy, 1)
        _, end = _jalali_month_range(jy, 12)
        return _result(start, end, "year", str(start.year), original)
    return None


# Thai month names; years are usually Buddhist Era (2570 = 2027 CE).
_TH_MONTHS = {"มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4,
              "พฤษภาคม": 5, "มิถุนายน": 6, "กรกฎาคม": 7, "สิงหาคม": 8,
              "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11, "ธันวาคม": 12}


def _asian_date(s: str, original: str) -> dict | None:
    """ZH/JA/KO numeric dates (2027年9月15日, 2027년 9월, 2027年秋),
    VI numeric dates (tháng 9 năm 2027) and TH month names (กันยายน 2570)."""
    # Exact day: 2027年9月15日 / 2027년 9월 15일 / 2027年九月十五日
    m = re.search(rf"{_YEAR}\s*年\s*(\d{{1,2}})\s*月\s*(\d{{1,2}})\s*[日号]", s) or \
        re.search(rf"{_YEAR}\s*년\s*(\d{{1,2}})\s*월\s*(\d{{1,2}})\s*일", s)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)
    m = re.search(rf"{_YEAR}\s*年\s*([一二三四五六七八九十]{{1,3}})月"
                  rf"([一二三四五六七八九十]{{1,3}})日", s)
    if m:
        y = int(m.group(1))
        mo, d = _cn_number(m.group(2)), _cn_number(m.group(3))
        try:
            dt = date(y, mo, d)
        except (ValueError, TypeError):
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)

    # Quarter: 2027年第三季度 / 2027年第3季度 / 2027년 3분기
    m = re.search(rf"{_YEAR}\s*年\s*第?\s*([1-4一二三四])\s*季度", s) or \
        re.search(rf"{_YEAR}\s*년\s*([1-4])\s*분기", s)
    if m:
        y = int(m.group(1))
        q = int(m.group(2)) if m.group(2).isdigit() else _CN_DIGITS[m.group(2)]
        return _period(y, (q - 1) * 3 + 1, q * 3, "quarter", f"Q{q} {y}", original)

    # Half year: 2027年上半年/下半年, 2027년 상반기/하반기
    m = re.search(rf"{_YEAR}\s*年\s*([上下])半年", s) or \
        re.search(rf"{_YEAR}\s*년\s*([상하])반기", s)
    if m:
        y = int(m.group(1))
        h = 1 if m.group(2) in ("上", "상") else 2
        return _period(y, 1 if h == 1 else 7, 6 if h == 1 else 12,
                       "half", f"H{h} {y}", original)

    # Season: 2027年秋 / 2027年秋季, 2027년 가을
    m = re.search(rf"{_YEAR}\s*年\s*(春|夏|秋|冬)(?:季|天)?", s)
    if m:
        label, first_m, last_m = {"春": ("Spring", 3, 5), "夏": ("Summer", 6, 8),
                                  "秋": ("Autumn", 9, 11), "冬": ("Winter", 12, 2)}[m.group(2)]
        return _period(int(m.group(1)), first_m, last_m, "season",
                       f"{label} {m.group(1)}", original)
    m = re.search(rf"{_YEAR}\s*년\s*(봄|여름|가을|겨울)", s)
    if m:
        label, first_m, last_m = {"봄": ("Spring", 3, 5), "여름": ("Summer", 6, 8),
                                  "가을": ("Autumn", 9, 11), "겨울": ("Winter", 12, 2)}[m.group(2)]
        return _period(int(m.group(1)), first_m, last_m, "season",
                       f"{label} {m.group(1)}", original)

    # Early/mid/late: 2027年初/年中/年底/年末, 2027년 초/중반/말
    m = re.search(rf"{_YEAR}\s*年\s*(初|中|底|末)", s) or \
        re.search(rf"{_YEAR}\s*년\s*(초|중반|말)", s)
    if m:
        label, first_m, last_m = {"初": ("Early", 1, 3), "초": ("Early", 1, 3),
                                  "中": ("Mid", 5, 8), "중반": ("Mid", 5, 8),
                                  "底": ("Late", 10, 12), "末": ("Late", 10, 12),
                                  "말": ("Late", 10, 12)}[m.group(2)]
        return _period(int(m.group(1)), first_m, last_m, "part_of_year",
                       f"{label} {m.group(1)}", original)

    # Month: 2027年9月 / 2027年九月 / 2027년 9월
    m = re.search(rf"{_YEAR}\s*年\s*(\d{{1,2}})\s*月", s) or \
        re.search(rf"{_YEAR}\s*년\s*(\d{{1,2}})\s*월", s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if not 1 <= mo <= 12:
            return None
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)
    m = re.search(rf"{_YEAR}\s*年\s*([一二三四五六七八九十]{{1,3}})月", s)
    if m:
        y, mo = int(m.group(1)), _cn_number(m.group(2))
        if not mo or not 1 <= mo <= 12:
            return None
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)

    # Vietnamese: ngày 15 tháng 9 năm 2027 / tháng 9 năm 2027 / quý 3 năm 2027
    m = re.search(rf"(?:ngày\s+)?(\d{{1,2}})\s+tháng\s+(\d{{1,2}})\s+năm\s+{_YEAR}\b", s)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)
    m = re.search(rf"\bquý\s+([1-4])\s+năm\s+{_YEAR}\b", s)
    if m:
        q, y = int(m.group(1)), int(m.group(2))
        return _period(y, (q - 1) * 3 + 1, q * 3, "quarter", f"Q{q} {y}", original)
    m = re.search(rf"\btháng\s+(\d{{1,2}})\s+năm\s+{_YEAR}\b", s)
    if m:
        mo, y = int(m.group(1)), int(m.group(2))
        if not 1 <= mo <= 12:
            return None
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)

    # Thai: 15 กันยายน 2570 / กันยายน 2570 (Buddhist year -> CE; CE years
    # as written are also accepted)
    th_month = "(" + "|".join(_TH_MONTHS) + ")"
    m = re.search(rf"(\d{{1,2}})\s+{th_month}\s+(25\d{{2}}|20\d{{2}})\b", s)
    if m:
        d, mo, y = int(m.group(1)), _TH_MONTHS[m.group(2)], int(m.group(3))
        y = y - 543 if y > 2400 else y
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)
    m = re.search(rf"{th_month}\s+(25\d{{2}}|20\d{{2}})\b", s)
    if m:
        mo, y = _TH_MONTHS[m.group(1)], int(m.group(2))
        y = y - 543 if y > 2400 else y
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)
    return None


def normalize_date(text: str, reference: date | None = None) -> dict | None:
    """Parse a date phrase (or a snippet containing one). None if unresolved.

    `reference` (default: today) anchors relative phrases: "next year",
    month-day-without-year ("January 8" -> that date when it is upcoming
    within ~6 months; a just-passed month-day stays in the past and is
    never rolled a year forward), "end of December".
    The crawler passes the item's publication date when known."""
    if not text:
        return None
    original = text.strip()
    s = " " + normalize_arabic_script(original.lower()) + " "
    ref = reference or date.today()

    # ISO date: 2027-09-15
    m = re.search(rf"\b{_YEAR}-(\d{{2}})-(\d{{2}})\b", s)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)

    # ZH/JA/KO numeric dates (distinct script, no clash with the patterns below)
    asian = _asian_date(s, original)
    if asian:
        return asian

    # AR/FA Jalali/Hijri months, ar/fa quarters/halves/parts (distinct
    # script and year ranges, no clash with the Gregorian patterns).
    arabic_persian = _arabic_persian_date(s, original)
    if arabic_persian:
        return arabic_persian

    # Exact: 15 September 2027 / 15. September 2027 / September 15, 2027 /
    # 15.09.2027 / 15 de septiembre de 2027 / 15 września 2027
    m = re.search(rf"\b(\d{{1,2}})\.?\s+(?:de\s+)?{_MONTH_RE}(?:\s+(?:de|del|di))?\s+{_YEAR}\b", s) or \
        re.search(rf"\b{_MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+{_YEAR}\b", s)
    if m:
        g = m.groups()
        if g[0].isdigit():
            d, mo, y = int(g[0]), MONTHS[g[1]], int(g[2])
        else:
            mo, d, y = MONTHS[g[0]], int(g[1]), int(g[2])
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)
    m = re.search(rf"\b(\d{{1,2}})\.(\d{{1,2}})\.{_YEAR}\b", s)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)

    # Quarter: Q3 2027 / T3 2027 (FR/ES/PT trimestre) / 3T 2027 /
    # 3. Quartal 2027 / 3º trimestre de 2027 / III kwartał 2027 /
    # third quarter (of) 2027 / tercer trimestre de 2027 / üçüncü çeyrek 2027
    m = re.search(rf"\b[tq]([1-4])\s*(?:/|-|de|del|of)?\s*{_YEAR}\b", s) or \
        re.search(rf"\b([1-4])t\s*(?:de\s+)?{_YEAR}\b", s) or \
        re.search(rf"\b([1-4])(?:\.|º|°|er|e|ème|eme)?\s*{_QUARTER_NOUNS}{_CONN}\s+{_YEAR}\b", s)
    if not m:
        m2 = re.search(rf"\b(iv|i{{1,3}})\s+{_QUARTER_NOUNS}{_CONN}\s+{_YEAR}\b", s)
        if m2:
            q = {"i": 1, "ii": 2, "iii": 3, "iv": 4}[m2.group(1)]
            y = int(m2.group(2))
            return _period(y, (q - 1) * 3 + 1, q * 3, "quarter", f"Q{q} {y}", original)
        m2 = re.search(rf"\bkuartal\s+(?:{_ORD_RE}|([1-4]))\s+{_YEAR}\b", s)
        if m2:  # Indonesian noun-first: "kuartal ketiga 2027" / "kuartal 3 2027"
            q = ORDINALS[m2.group(1)] if m2.group(1) else int(m2.group(2))
            y = int(m2.group(3))
            return _period(y, (q - 1) * 3 + 1, q * 3, "quarter", f"Q{q} {y}", original)
        m2 = re.search(rf"\b{_ORD_RE}\s+{_QUARTER_NOUNS}{_CONN}\s+{_YEAR}\b", s) or \
            re.search(rf"\b{_YEAR}(?:'nin|'nın|'nun|'nün)?\s+{_ORD_RE}\s+"
                      rf"(?:çeyreğinde|ceyreginde)\b", s)
        if m2:
            if m2.group(1).isdigit():  # Turkish year-first form
                y, q = int(m2.group(1)), ORDINALS[m2.group(2)]
            else:
                q, y = ORDINALS[m2.group(1)], int(m2.group(2))
            return _period(y, (q - 1) * 3 + 1, q * 3, "quarter", f"Q{q} {y}", original)
    if m:
        q, y = int(m.group(1)), int(m.group(2))
        return _period(y, (q - 1) * 3 + 1, q * 3, "quarter", f"Q{q} {y}", original)

    # Half year: H2 2027 / second half of 2027 / zweite Jahreshälfte 2027 /
    # segundo semestre de 2027 / deuxième semestre 2027 /
    # tweede helft van 2027 / druga połowa 2027 / 2027'nin ikinci yarısında
    m = re.search(rf"\bh([12])\s*{_YEAR}\b", s) or \
        re.search(rf"\b([12])(?:\.|º|°|er|e|ème|eme)?\s*{_HALF_NOUNS}{_CONN}\s+{_YEAR}\b", s)
    if not m:
        m2 = re.search(rf"\bsemester\s+{_ORD_RE}\s+{_YEAR}\b", s)
        if m2 and ORDINALS[m2.group(1)] in (1, 2):  # ID: "semester kedua 2027"
            h, y = ORDINALS[m2.group(1)], int(m2.group(2))
            return _period(y, 1 if h == 1 else 7, 6 if h == 1 else 12,
                           "half", f"H{h} {y}", original)
        m2 = re.search(rf"\b{_ORD_RE}\s+{_HALF_NOUNS}{_CONN}\s+{_YEAR}\b", s) or \
            re.search(rf"\b{_YEAR}(?:'nin|'nın|'nun|'nün)?\s+{_ORD_RE}\s+"
                      rf"(?:yarısında|yarisinda)\b", s)
        if m2:
            if m2.group(1).isdigit():  # Turkish year-first form
                y, h = int(m2.group(1)), ORDINALS[m2.group(2)]
            else:
                h, y = ORDINALS[m2.group(1)], int(m2.group(2))
            if h in (1, 2):
                return _period(y, 1 if h == 1 else 7, 6 if h == 1 else 12,
                               "half", f"H{h} {y}", original)
    if m:
        h, y = int(m.group(1)), int(m.group(2))
        return _period(y, 1 if h == 1 else 7, 6 if h == 1 else 12,
                       "half", f"H{h} {y}", original)

    # Season: Sommer 2026 / summer of 2027 / im Herbst 2027 /
    # verano de 2027 / l'été 2027 / latem 2027 / 2027 yazında (TR year-first)
    season_re = "(" + "|".join(sorted(SEASONS, key=len, reverse=True)) + ")"
    m = re.search(rf"\b{season_re}{_CONN}\s+{_YEAR}\b", s)
    season_word = m.group(1) if m else None
    season_year = m.group(2) if m else None
    if not m:
        m = re.search(rf"\b{_YEAR}(?:'nin|'nın|'nun|'nün)?\s+"
                      rf"(ilkbahar|sonbahar|yaz|kış|kis|bahar|güz|guz)"
                      rf"(?:ında|inde|unda|ünde|inda|unde)?\b", s)
        if m:
            season_year, season_word = m.group(1), m.group(2)
    if season_word:
        label, first_m, last_m = SEASONS[season_word]
        y = int(season_year)
        return _period(y, first_m, last_m, "season", f"{label} {y}", original)

    # Early / mid / late: Anfang/Mitte/Ende 2027, early 2028,
    # principios/finales de 2027, début/fin 2027, inizio/fine 2027,
    # início/fim de 2027, begin/eind 2027, na początku/na końcu 2027,
    # 2027 başında/ortasında/sonunda (TR year-first)
    parts = {"early": ("Early", 1, 3), "anfang": ("Early", 1, 3),
             "mid": ("Mid", 5, 8), "mitte": ("Mid", 5, 8),
             "late": ("Late", 10, 12), "ende": ("Late", 10, 12),
             "principios": ("Early", 1, 3), "principio": ("Early", 1, 3),
             "comienzos": ("Early", 1, 3), "comienzo": ("Early", 1, 3),
             "inicios": ("Early", 1, 3), "inicio": ("Early", 1, 3),
             "début": ("Early", 1, 3), "inizio": ("Early", 1, 3),
             "início": ("Early", 1, 3), "begin": ("Early", 1, 3),
             "początek": ("Early", 1, 3), "początku": ("Early", 1, 3),
             "poczatek": ("Early", 1, 3), "poczatku": ("Early", 1, 3),
             "mediados": ("Mid", 5, 8), "milieu": ("Mid", 5, 8),
             "metà": ("Mid", 5, 8), "meio": ("Mid", 5, 8),
             "midden": ("Mid", 5, 8), "medio": ("Mid", 5, 8),
             "środek": ("Mid", 5, 8), "środku": ("Mid", 5, 8), "srodku": ("Mid", 5, 8),
             "finales": ("Late", 10, 12), "fin": ("Late", 10, 12),
             "fine": ("Late", 10, 12), "fim": ("Late", 10, 12),
             "eind": ("Late", 10, 12), "einde": ("Late", 10, 12),
             "koniec": ("Late", 10, 12), "końcu": ("Late", 10, 12),
             "koncu": ("Late", 10, 12), "końcem": ("Late", 10, 12),
             # ID awal/pertengahan/akhir, VI đầu/giữa/cuối (năm 2027)
             "awal": ("Early", 1, 3), "pertengahan": ("Mid", 5, 8),
             "akhir": ("Late", 10, 12), "đầu": ("Early", 1, 3),
             "giữa": ("Mid", 5, 8), "cuối": ("Late", 10, 12)}
    parts_re = "(" + "|".join(sorted(parts, key=len, reverse=True)) + ")"
    m = re.search(rf"\b{parts_re}{_CONN}[-\s]+{_YEAR}\b", s)
    if not m:
        m2 = re.search(rf"\b{_YEAR}(?:'nin|'nın|'nun|'nün)?\s+"
                       rf"(başında|başlarında|basinda|ortasında|ortasinda|"
                       rf"sonunda|sonlarında|sonunda)\b", s)
        if m2:
            word = m2.group(2)
            label, first_m, last_m = (
                ("Early", 1, 3) if word.startswith(("baş", "bas")) else
                ("Mid", 5, 8) if word.startswith("orta") else ("Late", 10, 12))
            return _period(int(m2.group(1)), first_m, last_m, "part_of_year",
                           f"{label} {m2.group(1)}", original)
    if m:
        label, first_m, last_m = parts[m.group(1)]
        y = int(m.group(2))
        return _period(y, first_m, last_m, "part_of_year", f"{label} {y}", original)

    # Month: September 2027 / septiembre de 2027 / we wrześniu 2027 /
    # 2027 Eylül (year-first, common in TR)
    m = re.search(rf"\b{_MONTH_RE}{_CONN}\s+{_YEAR}\b", s)
    if m:
        mo, y = MONTHS[m.group(1)], int(m.group(2))
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)
    m = re.search(rf"\b{_YEAR}\s+{_MONTH_RE}\b", s)
    if m:
        y, mo = int(m.group(1)), MONTHS[m.group(2)]
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)

    # Beginning/end of a year: "beginning of 2027", "end of 2027"
    # (Anfang/Ende already handled above; EN beginning was missing).
    m = re.search(rf"\b(beginning|start|end|close) of\s+{_YEAR}\b", s)
    if m:
        y = int(m.group(2))
        if m.group(1) in ("beginning", "start"):
            return _period(y, 1, 3, "part_of_year", f"Early {y}", original)
        return _period(y, 10, 12, "part_of_year", f"Late {y}", original)

    # Month + day without year ("launch set for January 8", "6 de janeiro").
    # Date-sanity guard (Dec-2027 cluster, 2026-12-26): articles published
    # in late Dec 2026 reporting an event "on 17 December" / "on November 9"
    # were rolled a full year forward, inventing exact Dec/Nov 2027 release
    # days. A month-day that just passed (within 60 days before the
    # reference/publication date, incl. late-December dates read in
    # January) is that recent past event, never next year's. It is kept
    # aside and only returned if no genuinely future phrase below matches
    # ("revealed 19 December, launch in 2027" still yields 2027); the
    # crawler then drops it as past instead of resurrecting it as TBA.
    # Symmetrically, a month-day more than ~6 months ahead is ambiguous
    # (a December date mentioned in January is usually last December's
    # event), so no exact day is invented for it either. A bare month name
    # or bare future year elsewhere in the snippet never supplies the
    # missing year for such a day.
    past_month_day = None
    month_day_matches = []
    for pattern, month_first in (
            (rf"\b{_MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b"
             rf"(?!\s*,?\s*20\d\d)", True),
            (rf"\b(\d{{1,2}})\.?\s+(?:de\s+)?{_MONTH_RE}\b"
             rf"(?!\s+(?:de\s+)?20\d\d)", False)):
        for m in re.finditer(pattern, s):
            month_day_matches.append((m.start(), month_first, m))
    for _pos, month_first, m in sorted(month_day_matches,
                                       key=lambda item: item[0]):
        if month_first:
            mo, d = MONTHS[m.group(1)], int(m.group(2))
        else:
            d, mo = int(m.group(1)), MONTHS[m.group(2)]
        candidates = []
        for y in (ref.year - 1, ref.year, ref.year + 1):
            try:
                candidates.append(date(y, mo, d))
            except ValueError:
                pass
        recent_past = [dt for dt in candidates
                       if 0 < (ref - dt).days <= 60]
        if recent_past:
            if past_month_day is None:
                dt = recent_past[-1]
                past_month_day = _result(
                    dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {dt.year}",
                    original)
            continue  # a later phrase may still state a future date
        future = [dt for dt in candidates if dt >= ref]
        if future and (future[0] - ref).days <= 183:
            dt = future[0]
            return _result(dt, dt, "day",
                           f"{d} {MONTH_NAMES_EN[mo]} {dt.year}", original)
        # >6 months ahead without a year: ambiguous, invent nothing.

    # End/beginning of a named month without year ("end of December").
    m = re.search(rf"\b(end|beginning|start|late|early)\s+of\s+{_MONTH_RE}\b", s)
    if m:
        mo = MONTHS[m.group(2)]
        y = ref.year if mo >= ref.month else ref.year + 1
        start, end = _month_range(y, mo)
        if m.group(1) in ("end", "late"):
            start = date(y, mo, 21)
            label = f"Late {MONTH_NAMES_EN[mo]} {y}"
        else:
            end = date(y, mo, 10)
            label = f"Early {MONTH_NAMES_EN[mo]} {y}"
        return _result(start, end, "part_of_year", label, original)

    # Relative year: "next year", "nächstes Jahr", 明年, 내년, 来年,
    # "el próximo año", "l'année prochaine", "il prossimo anno",
    # "no próximo ano", "volgend jaar", "w przyszłym roku",
    # "gelecek yıl", "năm sau", "tahun depan", "ปีหน้า".
    if re.search(r"\bnext year\b|nächstes jahr|naechstes jahr|"
                 r"el próximo año|el proximo año|l'année prochaine|"
                 r"il prossimo anno|no próximo ano|no proximo ano|"
                 r"volgend jaar|w przyszłym roku|gelecek yıl|"
                 r"năm sau|tahun depan|ปีหน้า|明年|내년|来年|明年|明年|"
                 r"العام المقبل|العام القادم|سال اینده", s):
        y = ref.year + 1
        return _result(date(y, 1, 1), date(y, 12, 31), "year", str(y),
                       original)
    # "this year" only with a launch-ish context nearby (else it is
    # usually a sales/fiscal statement, not a release date).
    if re.search(r"\bthis year\b|今年|올해|今年", s) and re.search(
            r"launch|debut|premiere|on sale|上市|发布|출시|発売|登場", s):
        y = ref.year
        return _result(date(y, 1, 1), date(y, 12, 31), "year", str(y),
                       original)

    # Bare year in launch context inside a snippet: "ahead of 2027 launch",
    # "2027年上市", "2027년 출시", "launches in 2027", "coming in 2027".
    # "2027 model year" deliberately does not match (not a release date).
    # Launch verb + object + "in YYYY" also counts: "to launch its
    # first battery-swap model in 2027" (Lynk & Co, night crawl
    # 2026-12-31) fell through to Date TBA — same clause only
    # (no sentence/clause break, bounded), explicit "in" year.
    m = re.search(rf"(?:اطلاق|تدشین|طرح|عرضه|رونمایی|معرفی)[^.]{{0,30}}?"
                  rf"{_YEAR}(?!\d)", s) or \
        re.search(rf"{_YEAR}\s*(?:launch|debut|premiere|上市|发布|首发|"
                  rf"출시|発売|登場|tanıtım|lansman)\b", s) or \
        re.search(rf"\b(?:launch(?:es|ing)?|debut(?:s|ing)?|premiere|"
                  rf"coming|arrives?|arriving|on sale|goes on sale|"
                  rf"scheduled for|set for|planned for|due in)\s+"
                  rf"(?:in\s+)?{_YEAR}\b", s) or \
        re.search(rf"\b(?:launch(?:es|ing)?|debut(?:s|ing)?|"
                  rf"unveil(?:s|ing)?|introduc(?:e|es|ing)|"
                  rf"releas(?:e|es|ing))\b[^.,;:]{{0,80}}?"
                  rf"\bin\s+{_YEAR}\b", s) or \
        re.search(rf"\b{_YEAR}年\s*(?:上市|发布|首发|亮相|交付)", s) or \
        re.search(rf"\b{_YEAR}년\s*(?:출시|공개|발표)", s)
    if m:
        y = int(m.group(1))
        return _result(date(y, 1, 1), date(y, 12, 31), "year", str(y),
                       original)

    # Bare year (only when it is essentially the whole phrase, to avoid
    # matching model years inside long snippets): "2028", "in 2028", "ab 2028"
    m = re.fullmatch(rf"\s*(?:in|ab|from|starting|launch(?:ing)? in)?\s*{_YEAR}\s*\.?\s*", s)
    if m:
        y = int(m.group(1))
        return _result(date(y, 1, 1), date(y, 12, 31), "year", str(y), original)
    # Only a recent-past month-day was found: report it as the past date it
    # is (callers filtering to upcoming releases drop it), rather than
    # None, which would let "announced, date TBA" logic resurrect it.
    return past_month_day
