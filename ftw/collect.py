"""Collection orchestration: scrape Transfermarkt + SofaScore into a Dataset.

Resumable via the HTTP disk cache (only cache misses hit the network). Per-club
work is fanned out over a small thread pool, each thread owning its own Client.
The Dataset is mutated only on the main thread.
"""
from __future__ import annotations

import pickle
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import config
from . import sofa, tm, util
from .dataset import Dataset
from .http import DATA_DIR
from .problems import GROUPS

# Season ranges per data type (start years). Windows scored: 2019..2025.
CLUB_SEASONS = list(range(2017, 2026))    # club lists + tables (incl. MV baselines)
PERF_SEASONS = set(range(2018, 2026))     # minutes/age/position (Y-1 baseline..spell)
KADER_SEASONS = set(range(2017, 2026))    # market value (incl. Y-2 decline baseline)
TRANSFER_SEASONS = set(range(2019, 2026)) # transfer windows scored
RATING_SEASONS = set(range(2018, 2026))   # SofaScore ratings

WINDOW_SEASONS = list(range(2019, 2026))
DATASET_PATH = DATA_DIR / "dataset.pkl"

_local = threading.local()


def _client() -> "tm.Client":
    c = getattr(_local, "tm", None)
    if c is None:
        from .http import Client
        c = Client("tm", referer="https://www.transfermarkt.com/", verbose=False)
        _local.tm = c
    return c


def _scrape_club(league, season: int, club: dict) -> dict:
    c = _client()
    cid, slug = club["club_id"], club["slug"]
    res: dict = {"club": club, "league": league.code, "season": season}
    if season in PERF_SEASONS:
        res["roster"] = tm.club_performance(c, league, cid, slug, season)
    if season in KADER_SEASONS:
        res["squad_mv"] = tm.club_squad_values(c, cid, slug, season)
    if season in TRANSFER_SEASONS:
        res["transfers"] = {
            w: tm.club_transfers(c, league, cid, slug, season, window=w)
            for w in config.WINDOWS
        }
    return res


def _store_club(ds: Dataset, res: dict) -> None:
    club, season = res["club"], res["season"]
    cid = club["club_id"]
    ds.club_name[cid] = club["name"]
    ds.club_slug[cid] = club["slug"]
    ds.club_league[(cid, season)] = res["league"]
    if "roster" in res:
        ds.rosters[(cid, season)] = res["roster"]
    if "squad_mv" in res:
        ds.squad_mv[(cid, season)] = res["squad_mv"]
    if "transfers" in res:
        for w, tr in res["transfers"].items():
            ds.transfers[(cid, season, w)] = tr
            for d in tr.get("departures", []):
                ds.departures_by_pid.setdefault(d["pid"], []).append({
                    "club_id": cid, "season": season, "window": w,
                    "fee_eur": d["fee"].get("eur"), "fee_known": d["fee"].get("known"),
                    "is_loan": d["fee"].get("loan"), "mv": d.get("mv_at"),
                    "group": d.get("group"),
                    "to_club_id": d.get("counterpart_club_id"),
                })


def _compute_pos_rating_avg(ds: Dataset, league_code: str, season: int) -> None:
    """Minutes-weighted league average rating per position group."""
    acc: dict[str, list[float]] = {g: [0.0, 0.0] for g in GROUPS}  # [num, den]
    for (cid, s), roster in ds.rosters.items():
        if s != season or ds.club_league.get((cid, s)) != league_code:
            continue
        cname = ds.club_name.get(cid, "")
        for p in roster:
            if p.minutes <= 0 or p.group not in acc:
                continue
            r = ds.rating(league_code, season, p.name, cname, minutes=p.minutes)
            if r is None:
                continue
            acc[p.group][0] += r * p.minutes
            acc[p.group][1] += p.minutes
    for g, (num, den) in acc.items():
        if den > 0:
            ds.pos_rating_avg[(league_code, season, g)] = round(num / den, 3)


def build_dataset(leagues=None, *, workers: int = 4, save: bool = True,
                  log=print) -> Dataset:
    leagues = leagues or config.LEAGUES
    ds = Dataset(seasons=WINDOW_SEASONS)
    sofa_client = sofa.make_client(verbose=False)
    t0 = time.time()

    for league in leagues:
        log(f"\n=== {league.name} ({league.code}) ===")
        # ---- league lists + tables + ratings per season ----
        season_clubs: dict[int, list[dict]] = {}
        lc = _client()
        for season in CLUB_SEASONS:
            clubs = tm.league_clubs(lc, league, season)
            season_clubs[season] = clubs
            ds.clubs[(league.code, season)] = clubs
            standings = tm.league_standings(lc, league, season)
            for cid, st in standings.items():
                ds.standings[(cid, season)] = st
                if st.get("played"):
                    ds.matches[(cid, season)] = st["played"]
            if season in RATING_SEASONS:
                sid = sofa.tournament_season_id(sofa_client, league.sofa_tournament_id, season)
                if sid:
                    ratings = sofa.league_ratings(sofa_client, league.sofa_tournament_id, sid)
                    ds.ratings_index[(league.code, season)] = sofa.build_rating_index(ratings)
            log(f"  {util.season_label(season)}: "
                f"{len(clubs)} clubs"
                + ("" if season not in RATING_SEASONS else
                   f", {len(ds.ratings_index.get((league.code, season), {}))} rated"))

        # ---- per-club fan-out ----
        tasks = [(league, season, club)
                 for season in CLUB_SEASONS for club in season_clubs[season]]
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_scrape_club, lg, s, cl): (s, cl) for lg, s, cl in tasks}
            for fut in as_completed(futs):
                res = fut.result()
                _store_club(ds, res)
                done += 1
                if done % 25 == 0:
                    log(f"  scraped {done}/{len(tasks)} club-seasons "
                        f"({time.time()-t0:.0f}s)")

        # ---- league position-rating averages ----
        for season in RATING_SEASONS:
            _compute_pos_rating_avg(ds, league.code, season)

        if save:
            save_dataset(ds)
            log(f"  checkpoint saved ({time.time()-t0:.0f}s elapsed)")

    log(f"\nCollection complete in {time.time()-t0:.0f}s. "
        f"Clubs:{len(ds.club_name)} rosters:{len(ds.rosters)} "
        f"transfers:{len(ds.transfers)} ratings:{len(ds.ratings_index)}")
    if save:
        save_dataset(ds)
    return ds


def save_dataset(ds: Dataset, path: Path = DATASET_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        pickle.dump(ds, f, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(path)


def _remap_legacy_groups(ds: Dataset) -> None:
    """Remap pre-split 'W' winger group to 'LW'/'RW' using the stored position.

    Needed when loading a dataset built before the LW/RW split was introduced.
    """
    from config import to_slot
    changed = False
    pid_slot: dict[str, str] = {}
    for roster in ds.rosters.values():
        for p in roster:
            if p.group == "W":
                p.group = to_slot(p.position)
                changed = True
            pid_slot[p.pid] = p.group
    if not changed:
        return
    # Remap transfer record group labels too
    for tr in ds.transfers.values():
        for a in tr.get("arrivals", []):
            if a.get("group") == "W":
                a["group"] = to_slot(a.get("position", ""))
                pid_slot.setdefault(a["pid"], a["group"])
        for d in tr.get("departures", []):
            if d.get("group") == "W":
                d["group"] = to_slot(d.get("position", ""))
                pid_slot.setdefault(d["pid"], d["group"])
    # Remap departures_by_pid and recompute pos_rating_avg so no stale 'W' remains
    for pid, deps in ds.departures_by_pid.items():
        for d in deps:
            if d.get("group") == "W":
                d["group"] = pid_slot.get(pid, "LW")
    stale_keys = [k for k in ds.pos_rating_avg if k[2] == "W"]
    if stale_keys:
        lg_seasons = {(lg, s) for lg, s, _ in stale_keys}
        for k in stale_keys:
            ds.pos_rating_avg.pop(k, None)
        for lg, s in lg_seasons:
            _compute_pos_rating_avg(ds, lg, s)


def _json_client() -> "tm.Client":
    c = getattr(_local, "tm_json", None)
    if c is None:
        from .http import Client
        c = Client("tm_json", referer="https://www.transfermarkt.com/",
                   want_json=True, verbose=False)
        _local.tm_json = c
    return c


def _scrape_allcomp_one(cid: str, slug: str, season: int):
    try:
        mins, matches = tm.club_allcomp_performance(_client(), cid, slug, season)
        return cid, season, mins, matches, None
    except Exception as e:
        return cid, season, {}, 0, str(e)


def _scrape_injury_one(pid: str):
    try:
        inj = tm.player_injuries(_client(), pid, min_season=2018, max_season=2025)
        return pid, inj, None
    except Exception as e:
        return pid, {}, str(e)


def _scrape_dates_one(pid: str):
    try:
        moves = tm.player_transfer_history(_json_client(), pid)
        return pid, moves, None
    except Exception as e:
        return pid, [], str(e)


def enrich_dataset(ds: Dataset, *, workers: int = 6,
                   allcomp: bool = True, dates: bool = True, injuries: bool = True,
                   save: bool = True, log=print) -> Dataset:
    """Phase B enrichment: scrape all-competitions club minutes, exact winter
    transfer dates, and player injury histories into `ds` (100% cached & resumable)."""
    from . import analyze as A

    # Ensure Phase B attributes exist even on older pickled Datasets
    if not hasattr(ds, "allcomp_minutes"):
        ds.allcomp_minutes = {}
    if not hasattr(ds, "allcomp_matches"):
        ds.allcomp_matches = {}
    if not hasattr(ds, "injuries"):
        ds.injuries = {}
    if not hasattr(ds, "transfer_dates"):
        ds.transfer_dates = {}

    t0 = time.time()

    # ---- 1. All-competitions club performance (~1,066 pages) ----
    if allcomp:
        tasks = sorted({
            (cid, ds.club_slug.get(cid, ""), s)
            for (cid, s) in ds.rosters.keys()
            if ds.club_slug.get(cid)
        })
        log(f"\n[Phase B 1/3] All-competitions minutes: {len(tasks)} club-seasons ({workers} workers)...")
        done = errs = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_scrape_allcomp_one, cid, slug, s) for cid, slug, s in tasks]
            for fut in as_completed(futs):
                cid, s, mins, matches, err = fut.result()
                if err:
                    errs += 1
                elif mins or matches:
                    ds.allcomp_minutes[(cid, s)] = mins
                    if matches:
                        ds.allcomp_matches[(cid, s)] = matches
                done += 1
                if done % 100 == 0 or done == len(tasks):
                    log(f"  allcomp {done}/{len(tasks)} (errs={errs}, {time.time()-t0:.0f}s)")
        if save:
            save_dataset(ds)
            log(f"  checkpoint saved after allcomp ({len(ds.allcomp_matches)} club-seasons)")

    # Identify scored signings once to target exact dates & injuries cleanly
    if dates or injuries:
        res = A.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
        sigs = res["signings"]

    # ---- 2. Exact transfer dates for winter arrivals/exits (~1,545 JSON calls) ----
    if dates:
        win_pids = {s.pid for s in sigs if s.window == "winter" or s.spell_start_window == "winter"}
        for s in sigs:
            dep = ds.departure_of(s.pid, s.club_id, s.season, after_window=s.window)
            if dep and dep.get("window") == "winter":
                win_pids.add(s.pid)
        pids_sorted = sorted(win_pids)
        log(f"\n[Phase B 2/3] Exact transfer dates (winter moves): {len(pids_sorted)} players ({workers} workers)...")
        done = errs = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_scrape_dates_one, pid) for pid in pids_sorted]
            for fut in as_completed(futs):
                pid, moves, err = fut.result()
                if err:
                    errs += 1
                else:
                    for m in moves:
                        s_yr = tm._parse_season_start(m.season)
                        if s_yr is None or not m.date_iso or s_yr < 2018 or s_yr > 2025:
                            continue
                        if m.to_club_id:
                            ds.transfer_dates[(pid, m.to_club_id, s_yr, "in")] = m.date_iso
                        if m.from_club_id:
                            ds.transfer_dates[(pid, m.from_club_id, s_yr, "out")] = m.date_iso
                done += 1
                if done % 150 == 0 or done == len(pids_sorted):
                    log(f"  dates {done}/{len(pids_sorted)} (errs={errs}, {time.time()-t0:.0f}s)")
        if save:
            save_dataset(ds)
            log(f"  checkpoint saved after dates ({len(ds.transfer_dates)} exact dates)")

    # ---- 3. Player injury history across all scored signings (~4,881 players) ----
    if injuries:
        all_pids = sorted({s.pid for s in sigs})
        log(f"\n[Phase B 3/3] Player injury history: {len(all_pids)} players ({workers} workers)...")
        done = errs = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_scrape_injury_one, pid) for pid in all_pids]
            for fut in as_completed(futs):
                pid, inj_by_s, err = fut.result()
                if err:
                    errs += 1
                else:
                    for s_yr, rec in inj_by_s.items():
                        ds.injuries[(pid, s_yr)] = rec
                done += 1
                if done % 250 == 0 or done == len(all_pids):
                    log(f"  injuries {done}/{len(all_pids)} (errs={errs}, {len(ds.injuries)} records, {time.time()-t0:.0f}s)")
        if save:
            save_dataset(ds)
            log(f"  checkpoint saved after injuries ({len(ds.injuries)} player-season injury records)")

    log(f"\nPhase B enrichment complete in {time.time()-t0:.0f}s.")
    return ds


class DatasetUnavailableError(RuntimeError):
    """The dataset file exists but can't be loaded (e.g. an un-downloaded Git LFS pointer)."""


# Every Git LFS pointer file starts with this line (https://git-lfs.com spec v1).
_LFS_POINTER_PREFIX = b"version https://git-lfs"


def load_dataset(path: Path = DATASET_PATH) -> Dataset | None:
    """Load the pickled Dataset; None if the file doesn't exist.

    Raises DatasetUnavailableError with a fix-it message when the file is a Git LFS
    pointer (the repo was cloned or deployed without downloading LFS files) or is
    truncated/corrupt, instead of an opaque UnpicklingError."""
    if not path.exists():
        return None
    with open(path, "rb") as f:
        if f.read(len(_LFS_POINTER_PREFIX)) == _LFS_POINTER_PREFIX:
            raise DatasetUnavailableError(
                f"{path.name} is a Git LFS pointer, not the dataset itself: this copy of the "
                "repo was cloned or deployed without downloading Git LFS files. Install Git LFS "
                "and run `git lfs pull` (or make sure your host fetches LFS files), then try again."
            )
        f.seek(0)
        try:
            ds = pickle.load(f)
        except (pickle.UnpicklingError, EOFError) as e:
            raise DatasetUnavailableError(
                f"{path.name} could not be read ({type(e).__name__}: {e}). It may be truncated "
                "or corrupt: re-download it with `git lfs pull`, or rebuild it with "
                "`python run.py collect`."
            ) from e
    # Backfill Phase B attributes on older pickles
    for attr in ("allcomp_minutes", "allcomp_matches", "injuries", "transfer_dates"):
        if not hasattr(ds, attr):
            setattr(ds, attr, {})
    _remap_legacy_groups(ds)
    return ds
