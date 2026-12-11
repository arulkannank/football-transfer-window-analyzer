"""Parsing & normalization helpers shared across scrapers."""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata

# ----- money / market value -------------------------------------------------
_NUM = re.compile(r"([\d][\d.,]*)\s*(bn|m|k|th)?", re.I)


def parse_money(text: str | None) -> dict:
    """Parse a Transfermarkt fee string.

    Returns {'eur': int|None, 'loan': bool, 'free': bool, 'known': bool}.
    'known' is False for '-', '?', 'draft' etc. (fee genuinely unknown/none).
    A free or loan move has eur=0 unless an explicit loan fee is present.
    """
    out = {"eur": None, "loan": False, "free": False, "known": False}
    if not text:
        return out
    t = text.strip().lower().replace("\xa0", " ")
    if not t or t in {"-", "?", "draft", "n.a.", "na"}:
        return out
    if "loan" in t:
        out["loan"] = True
        if "end of loan" in t or "loan transfer" in t or "loan fee" not in t:
            out["eur"] = 0
            out["known"] = True
            # a loan with an explicit fee falls through to number parsing below
            if "loan fee" not in t:
                return out
    if "free" in t:
        out["free"] = True
        out["eur"] = 0
        out["known"] = True
        return out
    m = _NUM.search(t)
    if not m:
        return out
    num = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    mult = {"bn": 1_000_000_000, "m": 1_000_000, "k": 1_000, "th": 1_000}.get(unit, 1)
    out["eur"] = int(round(num * mult))
    out["known"] = True
    return out


def parse_mv(text: str | None) -> int | None:
    """Parse a market-value string like '€75.00m' -> 75000000."""
    if not text:
        return None
    t = text.strip().lower()
    if not t or t in {"-", "?"}:
        return None
    m = _NUM.search(t)
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    mult = {"bn": 1_000_000_000, "m": 1_000_000, "k": 1_000, "th": 1_000}.get(unit, 1)
    return int(round(num * mult))


# ----- text / names ---------------------------------------------------------
# Characters that NFKD does not decompose into ASCII base letters
_TRANSLIT = str.maketrans({
    "ł": "l", "Ł": "L",
    "đ": "d", "Đ": "D",
    "ð": "d", "Ð": "D",
    "ø": "o", "Ø": "O",
    "ß": "ss",
    "æ": "ae", "Æ": "AE",
    "œ": "oe", "Œ": "OE",
    "ı": "i", "İ": "I",
    "þ": "th", "Þ": "Th",
})


def strip_accents(s: str) -> str:
    s = s.translate(_TRANSLIT)
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


_PUNCT = re.compile(r"[^a-z0-9 ]+")
_WS = re.compile(r"\s+")


def norm_name(name: str | None) -> str:
    """Normalize a player name for cross-source matching."""
    if not name:
        return ""
    s = strip_accents(name).lower()
    s = s.replace(".", " ").replace("-", " ").replace("'", " ")
    s = _PUNCT.sub(" ", s)
    return _WS.sub(" ", s).strip()


def name_keys(name: str) -> set[str]:
    """Candidate match keys: full normalized name + 'firstinitial lastname'."""
    n = norm_name(name)
    keys = {n}
    parts = n.split()
    if len(parts) >= 2:
        keys.add(f"{parts[0][0]} {parts[-1]}")
        keys.add(parts[-1])  # surname only (weak; used as last resort)
    return {k for k in keys if k}


# ----- ids / dates ----------------------------------------------------------
_VEREIN = re.compile(r"/verein/(\d+)")
_SPIELER = re.compile(r"/spieler/(\d+)")


def club_id_from_href(href: str | None) -> str | None:
    if not href:
        return None
    m = _VEREIN.search(href)
    return m.group(1) if m else None


def player_id_from_href(href: str | None) -> str | None:
    if not href:
        return None
    m = _SPIELER.search(href)
    return m.group(1) if m else None


def parse_date(s: str | None) -> _dt.date | None:
    if not s:
        return None
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y", "%d.%m.%Y"):
        try:
            return _dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def window_of(date: _dt.date | None) -> str:
    """Map a transfer date to its window. Jan/Feb -> winter, else summer."""
    if date is None:
        return "summer"
    return "winter" if date.month in (1, 2) else "summer"


def season_label(year: int) -> str:
    return f"{year % 100:02d}/{(year + 1) % 100:02d}"


def season_end_date(year: int) -> _dt.date:
    """End of the <year>/<year+1> season (used for 'end of season' MV lookup)."""
    return _dt.date(year + 1, 6, 30)


def parse_int(text: str | None) -> int | None:
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def parse_minutes(text: str | None) -> int:
    """'2.788'' -> 2788 ; '-' -> 0. TM uses '.' as a thousands separator."""
    if not text:
        return 0
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else 0


# ----- club / reserve-team detection ----------------------------------------
# Whole-token reserve/youth markers (never substring-matched so 'atletic' won't
# match 'atletico' and 'barcelona' won't match 'RCD Espanyol Barcelona').
_UNCONDITIONAL_RESERVE_TOKENS = frozenset({
    "castilla", "atletic", "primavera", "mestalla", "promesas", "futuro",
    "mirandilla", "vetusta", "fabril", "jong",
    "u23", "u21", "u20", "u19", "u18", "u17",
    "youth", "jugend", "juvenil", "reserve", "reserves", "ii", "b", "yth", "academy",
})
_UNCONDITIONAL_RESERVE_PHRASES = (
    "next gen", "sub 23", "sub 21", "sub 20", "sub 19", "sub 18",
    "under 23", "under 21", "under 19", "under 18", "b team", "b ii",
)
# Spanish B-team names that are also common senior-club prefixes (e.g. 'Fortuna Köln',
# 'Deportivo La Coruña', 'Atlético de Madrid') — only count when NOT the leading token.
_SUFFIX_RESERVE_TOKENS = frozenset({"fortuna", "deportivo", "atletico", "madrileno"})

_DROP_CLUB_TOKENS = frozenset({
    "fc", "cf", "ac", "afc", "sc", "ssc", "as", "rc", "rcd", "ud", "cd", "sd", "sv",
    "vfl", "vfb", "tsg", "fsv", "ogc", "losc", "osc", "aj", "us", "ss", "ca", "sl",
    "gd", "rb", "kv", "bv", "b", "ii", "1", "04", "05", "1899", "1907", "1909", "1913",
    "1919", "29", "club", "clube", "de", "la", "el", "del", "di", "real", "sad",
    "racing", "olympique", "olymp", "stade", "sporting", "calcio", "balompie", "alsace",
    "borussia", "futebol", "spvgg",
})
_PREFIX_IGNORE_TOKENS = frozenset({
    "fc", "cf", "ac", "afc", "sc", "ssc", "as", "rc", "rcd", "ud", "cd", "sd", "sv",
    "vfl", "vfb", "tsg", "fsv", "ogc", "losc", "osc", "aj", "us", "ss", "ca", "sl",
    "gd", "rb", "kv", "bv", "1", "real", "club", "clube", "de", "la", "el", "del", "di",
})
_CLUB_ABBREV_MAP: dict[str, tuple[str, ...]] = {
    "utd": ("united",),
    "atl": ("atletico",),
    "depor": ("deportivo",),
    "juve": ("juventus",),
    "man": ("manchester",),
    "sheff": ("sheffield",),
    "olymp": ("olympique",),
    "gr": ("greuther",),
    "sg": ("saint", "germain"),
    "brom": ("bromwich",),
    "brestois": ("brest",),
    "mgladbach": ("monchengladbach",),
    "gladbach": ("monchengladbach",),
}
# Unique reserve nicknames that imply a specific parent-club token once stripped
_RESERVE_IMPLIED_PARENT: dict[str, str] = {
    "madrileno": "madrid",
    "fabril": "coruna",
}
# Rival-identifying tokens: if present on either side, the other side must also carry it
# (except when 'atletico' was already stripped as a genuine trailing B-team suffix like 'Sevilla Atlético').
_HARD_RIVAL_TOKENS = frozenset({
    "atletico", "athletic", "inter", "internazionale",
    "espanyol", "rayo", "saint", "germain", "chievo",
})
_EXTRA_RESERVE_WORDS = frozenset({
    "next", "gen", "sub", "under", "team", "23", "21", "20", "19", "18", "17",
})


def _expand_club_tokens(toks: list[str]) -> list[str]:
    out: list[str] = []
    for t in toks:
        out.extend(_CLUB_ABBREV_MAP.get(t, (t,)))
    return out


def _has_reserve_marker(norm_from: str) -> bool:
    toks = _expand_club_tokens(norm_from.split())
    if not toks:
        return False
    if any(t in _UNCONDITIONAL_RESERVE_TOKENS for t in toks):
        return True
    padded = " " + norm_from + " "
    if any(f" {p} " in padded for p in _UNCONDITIONAL_RESERVE_PHRASES):
        return True
    # Suffix-only markers (e.g. 'Celta Fortuna', 'Betis Deportivo', 'Sevilla Atlético'):
    # find first non-prefix token; only trigger if the marker appears AFTER it.
    non_prefix = [t for t in toks if t not in _PREFIX_IGNORE_TOKENS]
    if len(non_prefix) >= 2 and any(t in _SUFFIX_RESERVE_TOKENS for t in non_prefix[1:]):
        return True
    return False


def is_internal_promotion(from_name: str | None, club_name: str | None) -> bool:
    """True only when `from_name` is a reserve/youth team of `club_name`
    (e.g. Real Madrid Castilla, Atlético Madrid B, FC Barcelona Atlètic, Valencia
    Mestalla, RC Celta Fortuna, Betis Deportivo, Juventus Next Gen, Man City U21).

    Uses whole-token matching, strips suffix markers ('atletico', 'deportivo', 'fortuna')
    ONLY when they appear in suffix position, and enforces rival-disambiguator parity so
    cross-city rivals (Real Madrid Castilla <-> Atlético de Madrid, Atlético Madrid B <->
    Real Madrid, Milan Futuro <-> Inter Milan, Man Utd U21 <-> Man City, Paris FC B <->
    PSG) never collide."""
    if not from_name or not club_name:
        return False
    f, c = norm_name(from_name), norm_name(club_name)
    if not f or not c or f == c:
        return False
    if not _has_reserve_marker(f):
        return False

    ftoks = _expand_club_tokens(f.split())
    ctoks = _expand_club_tokens(c.split())
    non_pref_idx = [i for i, t in enumerate(ftoks) if t not in _PREFIX_IGNORE_TOKENS]
    first_np = non_pref_idx[0] if non_pref_idx else -1

    f_core: set[str] = set()
    implied: set[str] = set()
    for i, t in enumerate(ftoks):
        if t in _RESERVE_IMPLIED_PARENT and (t in _UNCONDITIONAL_RESERVE_TOKENS or i != first_np):
            implied.add(_RESERVE_IMPLIED_PARENT[t])
        if (
            len(t) < 2
            or t in _DROP_CLUB_TOKENS
            or t in _UNCONDITIONAL_RESERVE_TOKENS
            or t in _EXTRA_RESERVE_WORDS
        ):
            continue
        if t in _SUFFIX_RESERVE_TOKENS and i != first_np:
            continue
        f_core.add(t)
    f_core |= implied

    c_core = {t for t in ctoks if len(t) >= 2 and t not in _DROP_CLUB_TOKENS}
    if not f_core or not c_core:
        return False
    if not f_core.issubset(c_core):
        return False

    for hr in _HARD_RIVAL_TOKENS:
        if (hr in c_core) != (hr in f_core):
            return False
    if ("united" in f_core and "city" in c_core) or ("city" in f_core and "united" in c_core):
        return False
    if "manchester" in c_core and (
        ("united" in c_core) != ("united" in f_core)
        or ("city" in c_core) != ("city" in f_core)
    ):
        return False
    return True
