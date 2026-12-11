"""Transfermarkt scrapers.

Page types used (all cached via ftw.http.Client):
  league clubs   /<slug>/startseite/wettbewerb/<CODE>/plus/?saison_id=<Y>
  league table   /<slug>/tabelle/wettbewerb/<CODE>?saison_id=<Y>     (matches played)
  performance    /<slug>/leistungsdaten/verein/<id>/reldata/<CODE>%26<Y>/plus/1
  transfers      /<slug>/transfers/verein/<id>/saison_id/<Y>/plus/1
  transfer hist  /ceapi/transferHistory/list/<pid>                   (JSON)
  mv history     /ceapi/marketValueDevelopment/graph/<pid>           (JSON)
"""
from __future__ import annotations

import datetime as _dt

from bs4 import BeautifulSoup

from .http import Client
from .models import PlayerSeason, TransferMove
from . import util

BASE = "https://www.transfermarkt.com"


try:
    import lxml  # noqa: F401
    _BS_PARSER = "lxml"
except ImportError:
    _BS_PARSER = "html.parser"


def _soup(client: Client, url: str) -> BeautifulSoup | None:
    html = client.get(url)
    if not html:
        return None
    return BeautifulSoup(html, _BS_PARSER)


# --- league level -----------------------------------------------------------
def league_clubs(client: Client, league, season: int) -> list[dict]:
    """Return [{'club_id','name','slug'}] for a league-season."""
    url = f"{BASE}/{league.slug}/startseite/wettbewerb/{league.code}/plus/?saison_id={season}"
    soup = _soup(client, url)
    if soup is None:
        return []
    out, seen = [], set()
    for a in soup.select("td.hauptlink a[href*='/startseite/verein/']"):
        href = a.get("href", "")
        cid = util.club_id_from_href(href)
        if not cid or cid in seen:
            continue
        seen.add(cid)
        slug = href.lstrip("/").split("/")[0]
        out.append({"club_id": cid, "name": a.get_text(strip=True), "slug": slug})
    return out


def league_standings(client: Client, league, season: int) -> dict[str, dict]:
    """Return {club_id: {position, played, points}} from the final league table."""
    url = f"{BASE}/{league.slug}/tabelle/wettbewerb/{league.code}?saison_id={season}"
    soup = _soup(client, url)
    if soup is None:
        return {}
    table = soup.select_one("table.items")
    if not table:
        return {}
    out: dict[str, dict] = {}
    for r in table.select("tbody tr"):
        tds = r.find_all("td", recursive=False)
        if len(tds) < 5:
            continue
        a = r.select_one("a[href*='/verein/']")
        cid = util.club_id_from_href(a.get("href")) if a else None
        if not cid:
            continue
        out[cid] = {
            "position": util.parse_int(tds[0].get_text(strip=True)),
            "played": util.parse_int(tds[3].get_text(strip=True)),
            "points": util.parse_int(tds[-1].get_text(strip=True)),
        }
    return out


def league_matches(client: Client, league, season: int) -> dict[str, int]:
    """Return {club_id: matches_played} (thin wrapper over league_standings)."""
    return {cid: s["played"] for cid, s in league_standings(client, league, season).items()
            if s.get("played")}


# --- club performance (minutes / age / position) ----------------------------
def _player_cell(td) -> tuple[str | None, str, str]:
    """Return (pid, name, position) from a posrela player cell."""
    a = td.select_one("td.hauptlink a[href*='/spieler/']") or \
        td.select_one("a[href*='/spieler/']")
    pid = util.player_id_from_href(a.get("href")) if a else None
    name = a.get_text(strip=True) if a else ""
    inner_rows = td.select("table.inline-table tr")
    pos = ""
    if len(inner_rows) >= 2:
        pos = inner_rows[-1].get_text(strip=True)
    return pid, name, pos


def club_performance(client: Client, league, club_id: str, slug: str,
                     season: int) -> list[PlayerSeason]:
    url = (f"{BASE}/{slug}/leistungsdaten/verein/{club_id}"
           f"/reldata/{league.code}%26{season}/plus/1")
    soup = _soup(client, url)
    if soup is None:
        return []
    table = soup.select_one("table.items")
    if not table:
        return []
    from config import to_slot, POSITION_OVERRIDES
    out: list[PlayerSeason] = []
    for r in table.select("tbody > tr"):
        tds = r.find_all("td", recursive=False)
        if len(tds) < 5:
            continue
        pid, name, pos = _player_cell(tds[1])
        if not pid:
            continue
        pos = POSITION_OVERRIDES.get(pid, pos)
        age = util.parse_int(tds[2].get_text(strip=True))
        minutes = util.parse_minutes(tds[-1].get_text(strip=True))
        out.append(PlayerSeason(
            pid=pid, name=name, position=pos, group=to_slot(pos),
            age=age, minutes=minutes, club_id=club_id, season=season,
            league=league.code))
    return out


def club_allcomp_performance(client: Client, club_id: str, slug: str,
                             season: int) -> tuple[dict[str, int], int]:
    """Return ({pid: allcomp_minutes}, club_allcomp_matches) from the unfiltered
    all-competitions leistungsdaten page (league + UCL/UEL + domestic cups).

    `club_allcomp_matches` is taken as the maximum 'In squad' count across the
    squad (e.g. 59 for Man City 23/24 across all competitions)."""
    url = (f"{BASE}/{slug}/leistungsdaten/verein/{club_id}"
           f"/reldata/%26{season}/plus/1")
    soup = _soup(client, url)
    if soup is None:
        return {}, 0
    table = soup.select_one("table.items")
    if not table:
        return {}, 0
    hi = _header_index(table)
    squad_col = hi.get("In squad", 4)
    mins_by_pid: dict[str, int] = {}
    max_in_squad = 0
    for r in table.select("tbody > tr"):
        tds = r.find_all("td", recursive=False)
        if len(tds) < 5:
            continue
        pid, _name, _pos = _player_cell(tds[1])
        if not pid:
            continue
        mins = util.parse_minutes(tds[-1].get_text(strip=True))
        mins_by_pid[pid] = mins
        if squad_col < len(tds):
            in_sq = util.parse_int(tds[squad_col].get_text(strip=True))
            if in_sq and in_sq > max_in_squad:
                max_in_squad = in_sq
    return mins_by_pid, max_in_squad


def _parse_season_start(label: str | None) -> int | None:
    """Convert TM season string like '24/25' -> 2024."""
    if not label or "/" not in label:
        return None
    head = label.strip().split("/")[0]
    if not head.isdigit():
        return None
    y = int(head)
    return (2000 + y) if y < 100 else y


def player_injuries(client: Client, pid: str, *,
                    min_season: int = 2018, max_season: int = 2025) -> dict[int, dict]:
    """Scrape Transfermarkt injury history for `pid` across seasons in scope.

    Returns {season_start_year: {'games_missed': int, 'days': int, 'major': bool,
                                  'events': [{'from': iso|None, 'until': iso|None,
                                              'days': int, 'games_missed': int}]}}.
    Follows pagination (page/2, ...) only when needed to reach `min_season`."""
    out: dict[int, dict] = {}
    page = 1
    while page <= 5:
        url = (f"{BASE}/-/verletzungen/spieler/{pid}/plus/1"
               if page == 1 else
               f"{BASE}/-/verletzungen/spieler/{pid}/plus/1/page/{page}")
        soup = _soup(client, url)
        if soup is None:
            break
        table = soup.select_one("table.items")
        if not table:
            break
        rows = table.select("tbody > tr")
        if not rows:
            break
        oldest_seen: int | None = None
        for r in rows:
            tds = r.find_all("td", recursive=False)
            if len(tds) < 6:
                continue
            s_yr = _parse_season_start(tds[0].get_text(strip=True))
            if s_yr is None:
                continue
            oldest_seen = s_yr if oldest_seen is None else min(oldest_seen, s_yr)
            if s_yr < min_season or s_yr > max_season:
                continue
            d_from = util.parse_date(tds[2].get_text(strip=True))
            d_until = util.parse_date(tds[3].get_text(strip=True))
            days = util.parse_int(tds[4].get_text(strip=True)) or 0
            missed = util.parse_int(tds[5].get_text(strip=True)) or 0
            rec = out.setdefault(s_yr, {"games_missed": 0, "days": 0, "major": False, "events": []})
            rec["games_missed"] += missed
            rec["days"] += days
            if days > 0 or missed > 0:
                rec["events"].append({
                    "from": d_from.isoformat() if d_from else None,
                    "until": d_until.isoformat() if d_until else None,
                    "days": days,
                    "games_missed": missed,
                })
            if days >= 45 or missed >= 10 or rec["games_missed"] >= 12:
                rec["major"] = True
        # Only fetch next page if a next-page link exists AND we haven't passed min_season
        has_next = bool(soup.select_one(
            "li.tm-pagination__list-item--icon-next-page a, a[title*='next page']"
        ))
        if not has_next or (oldest_seen is not None and oldest_seen < min_season):
            break
        page += 1
    return out


# --- club transfers (arrivals / departures) ---------------------------------
def _header_index(table) -> dict[str, int]:
    idx = {}
    for i, th in enumerate(table.select("thead th")):
        idx[th.get_text(strip=True)] = i
    return idx


def _transfer_priority(row: dict) -> tuple:
    """Rank duplicate rows for the same player in one window so a permanent or
    disclosed-fee move always beats an 'End of loan' or blank row."""
    fee = row["fee"]
    is_loan = bool(fee.get("loan"))
    known = bool(fee.get("known"))
    eur = fee.get("eur") or 0
    is_free = bool(fee.get("free"))
    return (
        not is_loan,
        known and eur > 0,
        eur,
        is_free,
        known,
        row.get("mv_at") is not None,
    )


def _transfer_rows(table, league_code: str, season: int, *, incoming: bool) -> list[dict]:
    from config import to_slot, POSITION_OVERRIDES
    hi = _header_index(table)
    counterpart_col = hi.get("Left" if incoming else "Joined")
    fee_col = hi.get("Fee")
    mv_col = hi.get("Market value")
    age_col = hi.get("Age")
    rows: list[dict] = []
    idx_by_pid: dict[str, int] = {}
    for r in table.select("tbody > tr"):
        tds = r.find_all("td", recursive=False)
        if len(tds) < 3:
            continue
        pid, name, pos = _player_cell(tds[1])
        if not pid:
            continue
        pos = POSITION_OVERRIDES.get(pid, pos)
        cp_id = cp_name = None
        if counterpart_col is not None and counterpart_col < len(tds):
            # TM puts two links in the counterpart cell: a tiny crest link (which can
            # have doubled title text like 'Without ClubWithout Club') and a text link.
            links = tds[counterpart_col].select("a[href*='/verein/']")
            a = next((x for x in links if x.get_text(strip=True)),
                     links[0] if links else None)
            if a:
                cp_id = util.club_id_from_href(a.get("href"))
                cp_name = a.get_text(strip=True) or a.get("title")
        fee = util.parse_money(tds[fee_col].get_text(strip=True)) if fee_col is not None else util.parse_money(None)
        mv = util.parse_mv(tds[mv_col].get_text(strip=True)) if mv_col is not None else None
        age = util.parse_int(tds[age_col].get_text(strip=True)) if age_col is not None else None
        row = {
            "pid": pid, "name": name, "position": pos, "group": to_slot(pos),
            "age": age, "fee": fee, "mv_at": mv,
            "counterpart_club_id": cp_id, "counterpart_club_name": cp_name,
            "season": season, "league": league_code,
        }
        if pid in idx_by_pid:
            prev_i = idx_by_pid[pid]
            if _transfer_priority(row) > _transfer_priority(rows[prev_i]):
                rows[prev_i] = row
        else:
            idx_by_pid[pid] = len(rows)
            rows.append(row)
    return rows


def club_transfers(client: Client, league, club_id: str, slug: str,
                   season: int, window: str | None = None) -> dict:
    """Arrivals/departures for a club-season. window='summer'|'winter' filters
    via TM's w_s param (s/w); None returns the whole season."""
    if window in ("summer", "winter"):
        ws = "s" if window == "summer" else "w"
        url = (f"{BASE}/{slug}/transfers/verein/{club_id}/saison_id/{season}"
               f"/pos//detailpos/0/w_s/{ws}/plus/1")
    else:
        url = f"{BASE}/{slug}/transfers/verein/{club_id}/saison_id/{season}/plus/1"
    soup = _soup(client, url)
    out = {"arrivals": [], "departures": []}
    if soup is None:
        return out
    for box in soup.select("div.box"):
        head_el = box.select_one(".content-box-headline, h2")
        head = head_el.get_text(strip=True) if head_el else ""
        table = box.select_one("table.items")
        if not table:
            continue
        if head.startswith("Arrivals"):
            out["arrivals"] = _transfer_rows(table, league.code, season, incoming=True)
        elif head.startswith("Departures"):
            out["departures"] = _transfer_rows(table, league.code, season, incoming=False)
    return out


# --- club squad values (historical market value per player) ------------------
def club_squad_values(client: Client, club_id: str, slug: str,
                      season: int) -> dict[str, int]:
    """Return {pid: market_value_eur} from the kader page for that season.

    TM's kader/saison_id page carries the player's value AT THAT SEASON (a
    historical snapshot), which is exactly what the position-MV-decline layer
    and the per-season market-value sub-score need.
    """
    url = f"{BASE}/{slug}/kader/verein/{club_id}/saison_id/{season}/plus/1"
    soup = _soup(client, url)
    if soup is None:
        return {}
    table = soup.select_one("table.items")
    if not table:
        return {}
    out: dict[str, int] = {}
    for r in table.select("tbody > tr"):
        tds = r.find_all("td", recursive=False)
        if len(tds) < 3:
            continue
        a = tds[1].select_one("a[href*='/spieler/']")
        pid = util.player_id_from_href(a.get("href")) if a else None
        if not pid:
            continue
        mv = util.parse_mv(tds[-1].get_text(strip=True))
        if mv is not None:
            out[pid] = mv
    return out


# --- per-player JSON endpoints (optional; not required by the pipeline) ------
def player_transfer_history(client_json: Client, pid: str) -> list[TransferMove]:
    j = client_json.get_json(f"{BASE}/ceapi/transferHistory/list/{pid}")
    if not j:
        return []
    moves = []
    for t in j.get("transfers", []):
        if t.get("upcoming") or t.get("futureTransfer"):
            continue
        fee = util.parse_money(t.get("fee"))
        moves.append(TransferMove(
            pid=pid,
            date_iso=t.get("dateUnformatted") or None,
            season=t.get("season"),
            from_club_id=util.club_id_from_href((t.get("from") or {}).get("href")),
            to_club_id=util.club_id_from_href((t.get("to") or {}).get("href")),
            fee_eur=fee["eur"], fee_known=fee["known"],
            is_loan=fee["loan"], is_free=fee["free"],
            mv_at_eur=util.parse_mv(t.get("marketValue")),
        ))
    return moves


def player_mv_history(client_json: Client, pid: str) -> list[tuple[_dt.date, int]]:
    j = client_json.get_json(f"{BASE}/ceapi/marketValueDevelopment/graph/{pid}")
    if not j:
        return []
    pts = []
    for p in j.get("list", []):
        d = util.parse_date(p.get("datum_mw"))
        y = p.get("y")
        if d is not None and isinstance(y, (int, float)):
            pts.append((d, int(y)))
    pts.sort(key=lambda x: x[0])
    return pts


def mv_at(points: list[tuple[_dt.date, int]], when: _dt.date) -> int | None:
    """Market value as of `when` (most recent point on/before that date)."""
    val = None
    for d, v in points:
        if d <= when:
            val = v
        else:
            break
    if val is None and points:
        val = points[0][1]   # before first datapoint -> earliest known value
    return val
