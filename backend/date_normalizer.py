"""Deterministic date normalization for car-release announcements (EN + DE).

Zero-cost, zero-token first line of defence: vague statements such as
"Sommer 2026", "September 2027", "Q3 2027" or "Ende 2027" are turned into a
uniform structure:

    {"start": "2027-09-01", "end": "2027-09-30", "precision": "month",
     "label": "September 2027", "originalText": "September 2027"}

`precision` is one of: day, month, season, quarter, half, part_of_year, year.
Only snippets this parser cannot resolve may go to the optional LLM fallback
(see llm_fallback.py), which is disabled by default.
"""
from __future__ import annotations

import calendar
import re
from datetime import date

MONTHS = {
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
}
MONTH_NAMES_EN = ["", "January", "February", "March", "April", "May", "June",
                  "July", "August", "September", "October", "November", "December"]
SEASONS = {
    "spring": ("Spring", 3, 5), "frühling": ("Spring", 3, 5), "frühjahr": ("Spring", 3, 5),
    "fruehling": ("Spring", 3, 5), "fruehjahr": ("Spring", 3, 5),
    "summer": ("Summer", 6, 8), "sommer": ("Summer", 6, 8),
    "autumn": ("Autumn", 9, 11), "fall": ("Autumn", 9, 11), "herbst": ("Autumn", 9, 11),
    "winter": ("Winter", 12, 2),  # wraps into the next year
}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4,
            "erste": 1, "ersten": 1, "erstes": 1, "erstem": 1,
            "zweite": 2, "zweiten": 2, "zweites": 2, "zweitem": 2,
            "dritte": 3, "dritten": 3, "drittes": 3, "drittem": 3,
            "vierte": 4, "vierten": 4, "viertes": 4, "viertem": 4}
_YEAR = r"(20\d{2})"
_MONTH_RE = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"


def _result(start: date, end: date, precision: str, label: str, original: str) -> dict:
    return {"start": start.isoformat(), "end": end.isoformat(), "precision": precision,
            "label": label, "originalText": original.strip()}


def _month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def normalize_date(text: str) -> dict | None:
    """Parse a date phrase (or a snippet containing one). None if unresolved."""
    if not text:
        return None
    original = text.strip()
    s = " " + original.lower() + " "

    # ISO date: 2027-09-15
    m = re.search(rf"\b{_YEAR}-(\d{{2}})-(\d{{2}})\b", s)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            dt = date(y, mo, d)
        except ValueError:
            return None
        return _result(dt, dt, "day", f"{d} {MONTH_NAMES_EN[mo]} {y}", original)

    # Exact: 15 September 2027 / 15. September 2027 / September 15, 2027 / 15.09.2027
    m = re.search(rf"\b(\d{{1,2}})\.?\s+{_MONTH_RE}\s+{_YEAR}\b", s) or \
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

    # Quarter: Q3 2027 / 3. Quartal 2027 / third quarter (of) 2027 / drittes Quartal 2027
    m = re.search(rf"\bq([1-4])\s*(?:/|of\s+)?\s*{_YEAR}\b", s) or \
        re.search(rf"\b([1-4])\.\s*quartal\s+{_YEAR}\b", s)
    if not m:
        m2 = re.search(rf"\b({'|'.join(ORDINALS)})\s+(?:quarter|quartal)(?:\s+of)?\s+{_YEAR}\b", s)
        if m2:
            q, y = ORDINALS[m2.group(1)], int(m2.group(2))
            start, _ = _month_range(y, (q - 1) * 3 + 1)
            _, end = _month_range(y, q * 3)
            return _result(start, end, "quarter", f"Q{q} {y}", original)
    if m:
        q, y = int(m.group(1)), int(m.group(2))
        start, _ = _month_range(y, (q - 1) * 3 + 1)
        _, end = _month_range(y, q * 3)
        return _result(start, end, "quarter", f"Q{q} {y}", original)

    # Half year: H2 2027 / second half of 2027 / zweite Jahreshälfte 2027
    m = re.search(rf"\bh([12])\s*{_YEAR}\b", s)
    if not m:
        m2 = re.search(rf"\b({'|'.join(ORDINALS)})\s+(?:half|jahreshälfte|halbjahr)(?:\s+of)?\s+{_YEAR}\b", s)
        if m2 and ORDINALS[m2.group(1)] in (1, 2):
            h, y = ORDINALS[m2.group(1)], int(m2.group(2))
            start, _ = _month_range(y, 1 if h == 1 else 7)
            _, end = _month_range(y, 6 if h == 1 else 12)
            return _result(start, end, "half", f"H{h} {y}", original)
    if m:
        h, y = int(m.group(1)), int(m.group(2))
        start, _ = _month_range(y, 1 if h == 1 else 7)
        _, end = _month_range(y, 6 if h == 1 else 12)
        return _result(start, end, "half", f"H{h} {y}", original)

    # Season: Sommer 2026 / summer of 2027 / im Herbst 2027
    m = re.search(rf"\b({'|'.join(SEASONS)})(?:\s+of)?\s+{_YEAR}\b", s)
    if m:
        label, first_m, last_m = SEASONS[m.group(1)]
        y = int(m.group(2))
        start, _ = _month_range(y, first_m)
        _, end = _month_range(y + 1 if last_m < first_m else y, last_m)
        return _result(start, end, "season", f"{label} {y}", original)

    # Early / mid / late (+ DE): Anfang/Mitte/Ende 2027, early 2028
    parts = {"early": ("Early", 1, 3), "anfang": ("Early", 1, 3),
             "mid": ("Mid", 5, 8), "mitte": ("Mid", 5, 8),
             "late": ("Late", 10, 12), "ende": ("Late", 10, 12)}
    m = re.search(rf"\b({'|'.join(parts)})(?:\s+of)?[-\s]+{_YEAR}\b", s)
    if m:
        label, first_m, last_m = parts[m.group(1)]
        y = int(m.group(2))
        start, _ = _month_range(y, first_m)
        _, end = _month_range(y, last_m)
        return _result(start, end, "part_of_year", f"{label} {y}", original)

    # Month: September 2027
    m = re.search(rf"\b{_MONTH_RE}\s+{_YEAR}\b", s)
    if m:
        mo, y = MONTHS[m.group(1)], int(m.group(2))
        start, end = _month_range(y, mo)
        return _result(start, end, "month", f"{MONTH_NAMES_EN[mo]} {y}", original)

    # Bare year (only when it is essentially the whole phrase, to avoid
    # matching model years inside long snippets): "2028", "in 2028", "ab 2028"
    m = re.fullmatch(rf"\s*(?:in|ab|from|starting|launch(?:ing)? in)?\s*{_YEAR}\s*\.?\s*", s)
    if m:
        y = int(m.group(1))
        return _result(date(y, 1, 1), date(y, 12, 31), "year", str(y), original)
    return None
