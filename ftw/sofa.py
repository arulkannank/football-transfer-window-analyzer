"""SofaScore ratings scraper + TM<->Sofa name matching.

We only need a season-average rating per player per league-season. Positions and
minutes come from Transfermarkt, so matching is by (normalized name [+ team]).
"""
from __future__ import annotations

from difflib import SequenceMatcher

from .http import Client
from . import util

API = "https://api.sofascore.com/api/v1"
SOFA_REFERER = "https://www.sofascore.com/"

# Known TM -> SofaScore club-name aliases where normalized strings diverge
_TEAM_ALIASES = {
    "athletic bilbao": "athletic club",
    "chievo verona": "chievoverona",
    "1 fc nuremberg": "1 fc nurnberg",
    "borussia monchengladbach": "borussia m gladbach",
    "inter milan": "inter",
    "ac milan": "milan",
    "bayern munich": "fc bayern munchen",
    "fc bayern munich": "fc bayern munchen",
    "wolverhampton wanderers": "wolverhampton",
    "paris saint germain": "paris saint germain",
    "1 fc cologne": "1 fc koln",
}

_TEAM_STOP = {
    "fc", "cf", "ac", "afc", "sc", "ssc", "as", "rc", "rcd", "ud", "cd", "sd",
    "sv", "vfl", "vfb", "tsg", "rb", "fsv", "bsc", "ogc", "osc", "us", "uc",
    "ss", "cp", "sl", "gd", "ad", "ca", "de", "la", "le", "les", "del", "sad",
    "club", "calcio", "1", "04", "05", "07", "1899", "1909", "1913", "1846",
    "29", "63", "98", "kv", "nv", "bc", "cfc", "if", "fk", "balompie",
}

# Lightweight cache of team -> [(sofa_name, tokens, rating, minutes)] per index
_INDEX_CACHE: dict[tuple[int, int], tuple[dict[str, list[tuple[str, tuple[str, ...], float, int]]], dict[str, str | None]]] = {}


def _index_teams(index: dict):
    key = (id(index), len(index))
    cached = _INDEX_CACHE.get(key)
    if cached is not None:
        return cached
    by_team: dict[str, list[tuple[str, tuple[str, ...], float, int]]] = {}
    for pname, entries in index.items():
        toks = tuple(pname.split())
        for tnorm, rt, mins in entries:
            by_team.setdefault(tnorm, []).append((pname, toks, rt, mins))
    if len(_INDEX_CACHE) > 96:
        _INDEX_CACHE.clear()
    pair = (by_team, {})
    _INDEX_CACHE[key] = pair
    return pair


def _resolve_team(index: dict, team_name: str | None) -> str | None:
    """Resolve a Transfermarkt club name to the single best SofaScore team in `index`."""
    if not team_name:
        return None
    by_team, team_map = _index_teams(index)
    tn = util.norm_name(team_name)
    if not tn:
        return None
    if tn in team_map:
        return team_map[tn]

    cand_name = _TEAM_ALIASES.get(tn, tn)
    if cand_name in by_team:
        team_map[tn] = cand_name
        return cand_name

    # Exact substring / token-overlap scoring against the 18-20 teams in this league-season
    ctoks = set(cand_name.split()) - _TEAM_STOP
    best_team, best_score = None, 0.0
    for sf in by_team:
        if not sf:
            continue
        score = 0.0
        if sf == cand_name:
            score = 10.0
        else:
            stoks = set(sf.split()) - _TEAM_STOP
            overlap = ctoks & stoks
            if overlap:
                # Prefer full/high Jaccard overlap so 'manchester city' beats 'manchester united'
                jaccard = len(overlap) / max(1, len(ctoks | stoks))
                score = 2.0 + jaccard
                if cand_name in sf or sf in cand_name:
                    score += 1.0
            elif cand_name in sf or sf in cand_name:
                score = 1.5
            else:
                ratio = SequenceMatcher(None, cand_name, sf).ratio()
                if ratio >= 0.78:
                    score = ratio
        if score > best_score:
            best_score = score
            best_team = sf
    resolved = best_team if best_score >= 0.78 else None
    team_map[tn] = resolved
    return resolved


def _pick_by_minutes(cands: list[tuple[float, int]], tm_minutes: int | None,
                     strict: bool = False) -> float | None:
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0][0]
    if tm_minutes is not None:
        best = min(cands, key=lambda c: abs(c[1] - tm_minutes))
        if not strict or abs(best[1] - tm_minutes) <= max(180, 0.25 * max(tm_minutes, 1)):
            return best[0]
        return None
    return None if strict else max(cands, key=lambda c: c[1])[0]


def make_client(verbose: bool = True) -> Client:
    return Client("sofa", referer=SOFA_REFERER, want_json=True, verbose=verbose)


def tournament_season_id(client: Client, utid: int, season_year: int) -> int | None:
    """Map a season start year (2023) to SofaScore's season id via the '23/24' label."""
    j = client.get_json(f"{API}/unique-tournament/{utid}/seasons")
    if not j:
        return None
    label = util.season_label(season_year)             # '23/24'
    for s in j.get("seasons", []):
        if s.get("year") == label:
            return s.get("id")
    return None


def league_ratings(client: Client, utid: int, season_id: int) -> list[dict]:
    """Paginate the season statistics endpoint; return per-player ratings."""
    out: list[dict] = []
    offset, pages = 0, 1
    while True:
        params = {
            "limit": 100, "order": "-rating", "offset": offset,
            "accumulation": "total",
            "fields": "rating,appearances,minutesPlayed",
        }
        j = client.get_json(f"{API}/unique-tournament/{utid}/season/{season_id}/statistics",
                            params=params)
        if not j:
            break
        pages = j.get("pages", 1)
        for r in j.get("results", []):
            pl = r.get("player", {})
            out.append({
                "name": pl.get("name", ""),
                "team": (r.get("team") or {}).get("name", ""),
                "rating": r.get("rating"),
                "apps": r.get("appearances"),
                "minutes": r.get("minutesPlayed"),
            })
        offset += 100
        if offset // 100 >= pages:
            break
    return out


def build_rating_index(ratings: list[dict]) -> dict:
    """Index ratings for matching: exact name -> [(team_norm, rating, minutes)]."""
    idx: dict[str, list[tuple[str, float, int]]] = {}
    for r in ratings:
        rt = r.get("rating")
        if rt is None:
            continue
        key = util.norm_name(r["name"])
        if not key:
            continue
        idx.setdefault(key, []).append(
            (util.norm_name(r.get("team", "")), float(rt), r.get("minutes") or 0))
    return idx


def lookup_rating(index: dict, name: str, team_name: str | None = None,
                  tm_minutes: int | None = None) -> float | None:
    """Find a player's season rating; disambiguate and fuzzy-match within team.

    Matching cascade (high precision -> controlled recall):
      1. Exact normalized full-name match (disambiguated by team / minutes).
         Single-word mononyms require team match when team_name is provided so
         they never falsely hit another club's player.
      2. Team-scoped matching (within the resolved SofaScore club):
         a) Reversed / reordered token set ('Min-jae Kim' <-> 'Kim Min-jae')
         b) Token subset ('Idrissa Gueye' <-> 'Idrissa Gana Gueye',
            'Gabriel' <-> 'Gabriel Magalhaes' disambiguated via minutes)
         c) Shared surname + nickname/prefix or unique surname on team
            ('Max Kilman' <-> 'Maximilian Kilman', 'Andy' <-> 'Andrew',
             'Taty Castellanos' <-> 'Valentin Castellanos')
         d) High fuzzy ratio >= 0.84 within the same team
            ('Mykhaylo Mudryk' <-> 'Mykhailo Mudryk')
      3. Never falls back to cross-team surname-only matching.
    """
    key = util.norm_name(name)
    if not key:
        return None
    sf_team = _resolve_team(index, team_name) if team_name else None

    # 1. Exact full-name match
    cands = index.get(key)
    if cands:
        if sf_team:
            team_hits = [(rt, mins) for t, rt, mins in cands if t == sf_team]
            if team_hits:
                return _pick_by_minutes(team_hits, tm_minutes)
        if len(cands) == 1:
            # Multi-token exact names are safe across intra-league mid-season moves;
            # single-token mononyms (e.g. 'gabriel', 'pedro') must verify team if given.
            if " " in key or not team_name or sf_team is None:
                return cands[0][1]
        elif not sf_team or " " in key:
            return _pick_by_minutes([(rt, mins) for _, rt, mins in cands], tm_minutes)

    # 2. Team-scoped matching (handles order, middle names, nicknames, spelling variants)
    if sf_team:
        by_team, _ = _index_teams(index)
        roster = by_team.get(sf_team, [])
        toks = key.split()
        tset = set(toks)

        # 2a. Exact token-set match (reversed East Asian / multi-part names)
        if len(toks) >= 2:
            hits = [(rt, mins) for _, stoks, rt, mins in roster if set(stoks) == tset]
            if hits:
                return _pick_by_minutes(hits, tm_minutes)

        # 2b. Token subset / superset (middle names, mononyms on same team)
        sub_hits = []
        for _, stoks, rt, mins in roster:
            sset = set(stoks)
            if not sset:
                continue
            if (tset < sset or sset < tset) and (len(tset) >= 2 or len(sset) >= 2):
                sub_hits.append((rt, mins))
        if sub_hits:
            picked = _pick_by_minutes(sub_hits, tm_minutes, strict=(len(toks) == 1))
            if picked is not None:
                return picked

        # 2c. Same surname (last token len >= 4) on the same team
        if len(toks) >= 2 and len(toks[-1]) >= 4:
            surname = toks[-1]
            first = toks[0]
            same_sur = [(sn, stoks, rt, mins) for sn, stoks, rt, mins in roster
                        if stoks and stoks[-1] == surname]
            if same_sur:
                # Prefer compatible first name / nickname prefix (max/maximilian, andy/andrew, nico/nicolas)
                pref = [(rt, mins) for _, stoks, rt, mins in same_sur
                        if len(stoks) >= 2 and (
                            stoks[0][:2] == first[:2]
                            or stoks[0].startswith(first)
                            or first.startswith(stoks[0])
                        )]
                if pref:
                    return _pick_by_minutes(pref, tm_minutes)
                # Unique player with that surname on this team (e.g. Taty/Valentin Castellanos)
                if len(same_sur) == 1:
                    rt, mins = same_sur[0][2], same_sur[0][3]
                    if tm_minutes is None or abs(mins - tm_minutes) <= max(270, 0.35 * max(tm_minutes, 1)):
                        return rt

        # 2d. High fuzzy match within the same team (e.g. Mykhaylo/Mykhailo, Djordje/Dorde)
        best_rt, best_ratio = None, 0.0
        for sn, _, rt, mins in roster:
            ratio = SequenceMatcher(None, key, sn).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_rt = rt
        if best_ratio >= 0.84:
            return best_rt

    # 3. Fallback keys ONLY when team is unspecified or matches the resolved team
    for k in util.name_keys(name):
        if k == key or k not in index:
            continue
        fcands = index[k]
        if sf_team:
            team_hits = [(rt, mins) for t, rt, mins in fcands if t == sf_team]
            if team_hits:
                return _pick_by_minutes(team_hits, tm_minutes)
        elif not team_name:
            if len(fcands) == 1:
                return fcands[0][1]
            return _pick_by_minutes([(rt, mins) for _, rt, mins in fcands], tm_minutes)

    return None
