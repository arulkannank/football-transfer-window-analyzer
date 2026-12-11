"""Streamlit app: Dual-Axis Football Transfer-Window Analyzer.

Four views:
  1. Club report              — Sporting Impact + Financial ROI + Selling Execution +
                                Standalone Loans, 2D signing map, row-click Player Spell
                                Timeline drill-down, formation-aware problems
  2. Deal & Window Explorer   — Cross-league search & filter across all permanent
                                signings, club-windows, standalone loans, and sales
  3. League leaderboard       — 2D Club Recruitment Quadrant (Excess or Raw Shrunk),
                                Mature-cohort toggle, Outbound Sales & Bosman Leakage,
                                in-sample & strict (<=y) out-of-time validity
  4. Compare clubs            — Side-by-side 6-dimension profile + 2D signing overlay

Run:  streamlit run app.py
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

import config
from ftw import appdata
from ftw.collect import DatasetUnavailableError

st.set_page_config(page_title="Transfer Window Analyzer", page_icon="⚽", layout="wide")

SLOT_NAMES = config.SLOT_NAMES
LEAGUE_NAME = {lg.code: lg.name for lg in config.LEAGUES}
VIEWS = [
    "🏟️ Club report",
    "🔎 Deal & Window Explorer",
    "🏆 League leaderboard",
    "⚖️ Compare clubs",
]
VIEW_KEYS = {"club": 0, "explorer": 1, "leaderboard": 2, "compare": 3}
KEY_BY_IDX = {v: k for k, v in VIEW_KEYS.items()}


def league_label(codes) -> str:
    return ", ".join(LEAGUE_NAME.get(c, c) for c in str(codes).split(", ") if c)


@st.cache_resource(show_spinner="Loading Transfer Window Analyzer…")
def load(_sig: str):
    return appdata.load_app_bundle()


def fmt_eur(v, signed: bool = False) -> str:
    if v is None or pd.isna(v):
        return "—"
    v = float(v)
    sign = ("+" if v > 0 else ("−" if v < 0 else "")) if signed else ("−" if v < 0 else "")
    av = abs(v)
    if av >= 1e6:
        return f"{sign}€{av/1e6:.1f}m"
    if av >= 1e3:
        return f"{sign}€{av/1e3:.0f}k"
    return f"{sign}€{av:.0f}"


def _csv_bytes(df: pd.DataFrame) -> bytes:
    drop_cols = [c for c in ("season_evals",) if c in df.columns]
    clean = df.drop(columns=drop_cols) if drop_cols else df
    return clean.to_csv(index=False).encode("utf-8")


# ----------------------------------------------------------------------------
try:
    bundle = load(appdata.cache_signature())
except DatasetUnavailableError as e:
    st.error(f"**The dataset couldn't be loaded.** {e}")
    st.stop()
if bundle is None:
    st.error("No dataset or output bundle found. Build it first:  `python run.py collect && python run.py analyze`")
    st.stop()
results, sdf, ldf, odf, bdf, wdf, clubs, val, load_mode = bundle

rollups = results.get("rollups", {})
priors_all = results.get("league_priors", {})
priors_sport_all = results.get("league_priors_sporting", {})
priors_fin_all = results.get("league_priors_financial", {})

st.title("⚽ Transfer Window Analyzer")
st.caption(
    "Top-7 European leagues · 2019/20 – 2025/26 · Dual-Axis Buying + Outbound Sales + "
    "Standalone Loans · Transfermarkt + SofaScore"
)

with st.expander("ℹ️ Methodology & column guide — how the Dual-Axis model works"):
    st.markdown("""
**Dual-Axis Framework (Permanent Signings).** Every permanent transfer (including **loan-to-permanent** deals stitched across their full spell & combined fee, plus **same-window buy-and-flips**) is scored on **one unified, strictly monotonic 0–10 scale** across two orthogonal axes:

1. **Sporting Impact (0–10, fee-blind):** All-competitions availability (exact winter transfer dates + **date-bounded injury intervals** preventing cross-club winter contamination) combined with **minutes-shrunk within-(league, season, slot) SofaScore z-scores**. Prime-age flop-dump loan-outs penalise wasted contracted years; youth development loans (≤21) and club relegation gaps do not. **Cum. WAR** tracks cumulative elite-starter season-equivalents.
2. **Financial ROI (0–10, zero minutes coupling):** Adjusted for **position-specific age-depreciation curves** (`GK/DEF/MID/ATT`), elapsed calendar years, macro MV shocks (COVID 2019/20), **league-relative cost floor** (`35%` of league median fee, €300k–€3.0m, plus `55%` MV implicit sign-on cost floor for €0 frees), and **contract-amortised Bosman free exits** (so 5-year cornerstones aren't graded like 1-year contract terminations). Unknown-fee signings never double-count MV into Asset Return and carry reduced Financial weight (`25%`).
3. **Composite & Total Window:** `60% Sporting + 40% Financial` (aggregated via ex-ante investment weights with **zero outcome-conditioned dropping of cheap flops**, shrunk via Kish effective-N Empirical Bayes with **season-block cluster bootstrap CIs**). **Within-League Excess (`±vs League`)** removes league baseline differences for fair pan-European ranking.
4. **Outbound Sales & Standalone Loans:** Permanent departures are graded separately on **Sale Execution** (`sale fee vs MV at departure`), **Homegrown / Pre-19 Sales** (confirmed academy promotions plus players aged ≤ 23 with no paid arrival since 2019/20), and **Prime Bosman Asset Leakage** (`age ≤ 29, MV ≥ €2m` lost for free; all releases yield €0 realized value). Non-converting incoming loans are scored on a dedicated **Loan Impact** track (`80% Sporting + 20% Loan-Fee Efficiency`).
""")

# URL query-param deep-linking. Widgets are keyed and seeded from the URL only when
# they have no value yet: passing `index=` derived from the URL on every run changed
# the widget's identity after each switch, which silently discarded the next click.
qp = st.query_params
if "view" not in st.session_state:
    st.session_state["view"] = VIEWS[VIEW_KEYS.get(str(qp.get("view", "")).lower(), 0)]

view = st.sidebar.radio("View", VIEWS, key="view")
cur_view_key = KEY_BY_IDX[VIEWS.index(view)]
if qp.get("view") != cur_view_key:
    qp["view"] = cur_view_key

mature_only = st.sidebar.checkbox(
    "Mature windows only (≤2023/24)",
    value=False,
    help="Excludes 2024/25–2025/26 deals whose contracts & resale trajectories are still right-censored.",
)
if load_mode == "live":
    st.sidebar.caption("⚡ Live-scored from dataset (`python run.py analyze` refreshes precomputed cache).")
st.sidebar.markdown("---")
st.sidebar.caption(
    "**Reading the Dual-Axis:** **Sporting** = fee-blind pitch contribution; "
    "**Financial** = age/macro/Bosman-adjusted value creation; **Selling** = outbound sale "
    "execution minus prime Bosman leaks; **±vs League** = excess skill above league average."
)

# Active priors & DataFrame slices respecting Mature toggle consistently everywhere
priors = rollups.get("mature_league_priors", priors_all) if mature_only else priors_all
priors_sport = rollups.get("mature_league_priors_sporting", priors_sport_all) if mature_only else priors_sport_all
priors_fin = rollups.get("mature_league_priors_financial", priors_fin_all) if mature_only else priors_fin_all

sdf_active = sdf[sdf["is_mature"]].copy() if mature_only else sdf
wdf_active = wdf[wdf["is_mature"]].copy() if mature_only else wdf
ldf_active = (ldf[ldf["is_mature"]].copy() if (mature_only and not ldf.empty and "is_mature" in ldf.columns) else ldf)
odf_active = (odf[odf["is_mature"]].copy() if (mature_only and not odf.empty and "is_mature" in odf.columns) else odf)
bdf_active = (bdf[bdf["is_mature"]].copy() if (mature_only and not bdf.empty and "is_mature" in bdf.columns) else bdf)


# =============================================== SHARED SPELL TIMELINE UI ===
def _render_spell_timeline(row: pd.Series):
    """Render per-season minutes/injury bars, MV trajectory & table for one signing."""
    evals = row.get("season_evals") or []
    if not evals:
        st.info("No per-season breakdown stored for this signing.")
        return

    edf = pd.DataFrame(evals)
    edf["season_label"] = edf["season"].apply(lambda s: f"{int(s)%100:02d}/{(int(s)+1)%100:02d}")
    edf["mv_m"] = edf["mv_end_of_season"].apply(lambda v: round(v / 1e6, 2) if pd.notna(v) and v else None)
    edf["inj_mins"] = edf["games_missed_injury"].fillna(0) * 90

    st.markdown(
        f"**{row['player']}** · {row['club']} ({LEAGUE_NAME.get(row['league'], row['league'])}) · "
        f"{row['season_label']} {row['window']} · {SLOT_NAMES.get(row['group'], row['group'])} · "
        f"Fee {fmt_eur(row['fee_eur'])}"
        + (f" → Sold {fmt_eur(row['sale_fee_eur'])}" if row["sold"] else "")
    )
    m = st.columns(5)
    m[0].metric("Composite / Sport / Fin",
                f"{row['rating']:.2f} / {row['sporting']:.2f} / "
                + (f"{row['financial']:.2f}" if pd.notna(row["financial"]) else "—"))
    m[1].metric("Cum. WAR", f"{row['cumulative_impact']:.2f} szns")
    m[2].metric("Spell status", str(row["spell_status"]))
    m[3].metric("Date-bounded injuries", f"{int(row['injury_games_missed'])} games ({int(row['injury_days'])}d)")
    m[4].metric("Unadj → Adj Sporting",
                f"{row['sporting_unadj']:.2f} → {row['sporting']:.2f}"
                if pd.notna(row.get("sporting_unadj")) else "—")

    ca, cb = st.columns(2)
    ca.markdown("**Minutes played vs. injury-missed minutes (per season)**")
    mm = edf[["season_label", "minutes", "inj_mins", "season_sporting"]].melt(
        id_vars=["season_label", "season_sporting"],
        value_vars=["minutes", "inj_mins"],
        var_name="Type", value_name="Minutes",
    )
    mm["Type"] = mm["Type"].map({"minutes": "Played mins", "inj_mins": "Injury missed (~90m/g)"})
    ca.altair_chart(alt.Chart(mm).mark_bar().encode(
        x=alt.X("season_label:O", title="Season"),
        y=alt.Y("Minutes:Q", title="Minutes"),
        color=alt.Color("Type:N", scale=alt.Scale(
            domain=["Played mins", "Injury missed (~90m/g)"],
            range=["#2ca02c", "#d62728"])),
        tooltip=["season_label", "Type", "Minutes",
                 alt.Tooltip("season_sporting:Q", title="Season Sporting", format=".2f")]),
        width="stretch")

    cb.markdown("**Season Sporting & End-of-Season MV (€m)**")
    if edf["mv_m"].notna().any():
        mv_ch = alt.Chart(edf.dropna(subset=["mv_m"])).mark_line(point=True, color="#ff7f0e").encode(
            x=alt.X("season_label:O", title="Season"),
            y=alt.Y("mv_m:Q", title="Market Value (€m)"),
            tooltip=["season_label", alt.Tooltip("mv_m:Q", title="MV €m", format=".1f"),
                     "player_rating", "rating_z", "season_sporting"])
        if pd.notna(row.get("mv_at_purchase")) and row["mv_at_purchase"]:
            ref = alt.Chart(pd.DataFrame({"y": [row["mv_at_purchase"] / 1e6]})).mark_rule(
                strokeDash=[4, 4], color="#666").encode(y="y:Q")
            cb.altair_chart(mv_ch + ref, width="stretch")
        else:
            cb.altair_chart(mv_ch, width="stretch")
    else:
        cb.altair_chart(alt.Chart(edf).mark_bar(color="#1f77b4").encode(
            x=alt.X("season_label:O", title="Season"),
            y=alt.Y("season_sporting:Q", title="Season Sporting /10", scale=alt.Scale(domain=[0, 10])),
            tooltip=["season_label", "minutes", "player_rating", "rating_z", "season_sporting"]),
            width="stretch")

    disp_cols = [c for c in ["season_label", "minutes", "available", "date_fraction",
                             "games_missed_injury", "player_rating", "league_pos_rating",
                             "rating_z", "season_sporting_unadj", "season_sporting", "mv_m"]
                 if c in edf.columns]
    st.dataframe(edf[disp_cols].rename(columns={
        "season_label": "Season", "minutes": "Mins", "available": "Avail mins",
        "date_fraction": "Date frac", "games_missed_injury": "Inj g",
        "player_rating": "SofaScore", "league_pos_rating": "Slot avg",
        "rating_z": "Shrunk z", "season_sporting_unadj": "Unadj Sport",
        "season_sporting": "Adj Sport", "mv_m": "MV €m"}),
        width="stretch", hide_index=True)


# ============================================================ CLUB REPORT ===
def render_club():
    with st.sidebar:
        codes = sorted(clubs["leagues"].str.split(", ").explode().unique())
        name_to_code = {LEAGUE_NAME.get(c, c): c for c in codes}
        league_pick = st.selectbox("League", ["All leagues"] + list(name_to_code))
        pool = clubs if league_pick == "All leagues" else \
            clubs[clubs["leagues"].str.contains(name_to_code[league_pick], regex=False)]
        names = pool.sort_values("club")["club"].tolist()
        # Seed from the URL (else the default club) only when the current pick isn't
        # available: first load, returning to this view, or a league filter change.
        if st.session_state.get("club") not in names:
            qp_club = qp.get("club", "")
            st.session_state["club"] = (qp_club if qp_club in names
                                        else "Manchester City" if "Manchester City" in names
                                        else names[0])
        club_name = st.selectbox("Club", names, key="club")
        if qp.get("club") != club_name:
            qp["club"] = club_name

    crow = clubs[clubs["club"] == club_name].iloc[0]
    cid = crow["club_id"]
    cs = sdf_active[sdf_active["club_id"] == cid].copy()
    cw = wdf_active[wdf_active["club_id"] == cid].copy()
    cl = ldf_active[ldf_active["club_id"] == cid].copy() if not ldf_active.empty else pd.DataFrame()
    co = odf_active[odf_active["club_id"] == cid].copy() if not odf_active.empty else pd.DataFrame()
    cb = bdf_active[bdf_active["club_id"] == cid].copy() if not bdf_active.empty else pd.DataFrame()
    rated_w = cw[cw["window_rating_shrunk"].notna()]

    badge = "  ·  *(Mature ≤23/24 only)*" if mature_only else ""
    st.subheader(f"{club_name}  ·  {league_label(crow['leagues'])}{badge}")

    comp_v = crow["mature_rating_shrunk"] if mature_only else crow["rating_shrunk"]
    sp_v = crow["mature_sporting_shrunk"] if mature_only else crow["sporting_shrunk"]
    fn_v = crow["mature_financial_shrunk"] if mature_only else crow["financial_shrunk"]
    exc_v = crow["mature_excess"] if mature_only else crow["rating_excess"]
    n_sig = int(crow["mature_n"] or 0) if mature_only else int(crow["n_signings"] or 0)
    tw_v = crow.get("mature_total_window_score") if mature_only else crow.get("total_window_score")

    spend = cs.loc[cs["fee_eur"].notna(), "fee_eur"].sum()
    recouped = cs.loc[cs["sold"], "sale_fee_eur"].fillna(0).sum()
    net_val_eur = (cs["net_value_eur"].dropna().sum() if mature_only else
                   (crow["net_value_m"] * 1e6 if pd.notna(crow.get("net_value_m")) else None))

    k = st.columns(6)
    ci_txt = (f"; 95% block-boot CI {crow['lo']:.1f}–{crow['hi']:.1f}" if pd.notna(crow.get("lo")) else "")
    exc_str = f"{exc_v:+.2f} vs lg" if pd.notna(exc_v) else None
    k[0].metric("Composite", f"{comp_v}/10" if pd.notna(comp_v) else "—", delta=exc_str,
                help=f"Shrunk 60/40 Composite (raw {crow['rating']}/10); Excess Rank #{int(crow['excess_rank'])} "
                     f"of {len(clubs)}{ci_txt}.")
    k[1].metric("Sporting impact", f"{sp_v}/10" if pd.notna(sp_v) else "—",
                help=f"Fee-blind pitch contribution (raw {crow.get('sporting')}/10; "
                     f"Cum. WAR {crow.get('cumulative_impact')} seasons)")
    k[2].metric("Financial ROI", f"{fn_v}/10" if pd.notna(fn_v) else "—",
                help=f"Age/macro/Bosman-adjusted asset ROI (raw {crow.get('financial')}/10)")
    sell_v = crow.get("selling_score_shrunk")
    prem_s = f"{crow['sale_premium_pct']:+.0f}% vs MV" if pd.notna(crow.get("sale_premium_pct")) else None
    k[3].metric("Selling execution", f"{sell_v}/10" if pd.notna(sell_v) else "—", delta=prem_s,
                help=f"{int(len(co))} sales (€{co['fee_eur'].sum()/1e6 if not co.empty else 0:.0f}m) · "
                     f"Homegrown/pre-19 €{crow.get('academy_sales_m', 0):.0f}m · "
                     f"Bosman leaks €{cb['mv_lost_eur'].sum()/1e6 if not cb.empty else 0:.0f}m")
    k[4].metric("Net value created", fmt_eur(net_val_eur, signed=True),
                help=f"Spend {fmt_eur(spend)} · Recouped {fmt_eur(recouped)} · "
                     f"Signings {n_sig} · Standalone loans {len(cl)}")
    k[5].metric("Total window", f"{tw_v}/10" if pd.notna(tw_v) else "—",
                help="75% Buying Composite + 25% Selling Execution (clubs with ≥3 market sales).")

    lg = crow["leagues"].split(", ")[0]
    if lg in priors and pd.notna(comp_v):
        dc = round(comp_v - priors[lg], 2)
        ds_d = round((sp_v or 0) - priors_sport.get(lg, 0), 2)
        df_d = round((fn_v or 0) - priors_fin.get(lg, 0), 2)
        st.caption(
            f"{LEAGUE_NAME.get(lg, lg)} {'mature ' if mature_only else ''}averages: Composite **{priors[lg]}** "
            f"(this club **{'+' if dc>=0 else ''}{dc}**) · "
            f"Sporting **{priors_sport.get(lg, '—')}** (**{'+' if ds_d>=0 else ''}{ds_d}**) · "
            f"Financial **{priors_fin.get(lg, '—')}** (**{'+' if df_d>=0 else ''}{df_d}**)."
        )

    st.markdown("### Headlines")
    c1, c2, c3, c4 = st.columns(4)
    best_sig = cs.loc[cs["rating"].idxmax()] if not cs.empty else None
    worst_sig = cs.loc[cs["rating"].idxmin()] if not cs.empty else None
    best_win = rated_w.loc[rated_w["window_rating_shrunk"].idxmax()] if not rated_w.empty else None
    worst_win = rated_w.loc[rated_w["window_rating_shrunk"].idxmin()] if not rated_w.empty else None
    _signing_card(c1, "Best signing", best_sig, True)
    _signing_card(c2, "Worst signing", worst_sig, False)
    _window_card(c3, "Best window", best_win, True)
    _window_card(c4, "Worst window", worst_win, False)

    _strengths_weaknesses(cs, cw, crow)

    t = st.tabs([
        "📈 Overview & 2D map",
        "📋 Signings & Spell Timeline",
        "🪟 Windows",
        "💷 Outbound Sales & Trading",
        "🤝 Standalone Loans",
        "🩺 Squad problems",
        "🧭 By position",
    ])
    with t[0]:
        _overview(cs, lg)
    with t[1]:
        _signings_table_and_drilldown(cs, club_name)
    with t[2]:
        _windows_tab(cw, rated_w)
    with t[3]:
        _trading_and_outbound_tab(cs, co, cb, crow)
    with t[4]:
        _loans_tab(cl)
    with t[5]:
        _problems_tab(cid)
    with t[6]:
        _byposition_tab(cs)


def _compute_sw(cs, cw, crow, lg, by_pos):
    """Return (strengths, weaknesses) bullet strings respecting Mature toggle."""
    S, W = [], []
    if cs.empty:
        return S, W
    sp_d = crow.get("mature_sporting_excess") if mature_only else crow.get("sporting_excess")
    fn_d = crow.get("mature_financial_excess") if mature_only else crow.get("financial_excess")
    sp_d = float(sp_d) if pd.notna(sp_d) else 0.0
    fn_d = float(fn_d) if pd.notna(fn_d) else 0.0

    if sp_d >= 0.30 and fn_d >= 0.30:
        S.append(f"**Elite two-way recruiter**: beats {LEAGUE_NAME.get(lg, lg)} average on both "
                 f"Sporting (+{sp_d:.2f}) and Financial ROI (+{fn_d:.2f})")
    elif sp_d >= 0.30:
        S.append(f"**Strong on-pitch recruitment**: Sporting Impact +{sp_d:.2f} above league average")
    elif fn_d >= 0.30:
        S.append(f"**Strong value creator**: Financial ROI +{fn_d:.2f} above league average")

    if sp_d <= -0.30:
        W.append(f"**Low on-pitch return**: Sporting Impact {sp_d:.2f} below {LEAGUE_NAME.get(lg, lg)} average")
    if fn_d <= -0.30:
        W.append(f"**Destroys transfer value**: Financial ROI {fn_d:.2f} below league average")

    sell_exc = crow.get("selling_excess")
    if pd.notna(sell_exc):
        if sell_exc >= 0.35:
            S.append(f"**Elite selling club**: Outbound Selling {crow.get('selling_score_shrunk')}/10 "
                     f"(+{sell_exc:.2f} vs league, €{crow.get('sales_revenue_m', 0):.0f}m sales)")
        elif sell_exc <= -0.35:
            W.append(f"**Weak selling/retention**: Outbound Selling {crow.get('selling_score_shrunk')}/10 "
                     f"({sell_exc:.2f} vs league)")
    leak_m = crow.get("bosman_leakage_m") or 0.0
    if leak_m >= 60.0:
        W.append(f"**Heavy Bosman asset leakage**: €{leak_m:.0f}m of prime-age MV (age ≤ 29) walked for free")
    acad_m = crow.get("academy_sales_m") or 0.0
    if acad_m >= 80.0:
        S.append(f"**Strong homegrown / pre-19 sales**: €{acad_m:.0f}m from academy & pre-2019 U23 squad sales")

    nv = crow.get("mature_net_value_m") if mature_only else crow.get("net_value_m")
    if pd.notna(nv):
        if nv >= 50:
            S.append(f"**Builds squad equity**: {fmt_eur(nv * 1e6, signed=True)} net value created across scored deals")
        elif nv <= -50:
            W.append(f"**Heavy value write-down**: {fmt_eur(nv * 1e6, signed=True)} net value across scored deals")

    grp = (cs.assign(wr=cs["rating"] * cs["weight"]).groupby("group")
           .agg(wr=("wr", "sum"), wt=("weight", "sum"), n=("rating", "size")))
    grp["avg"] = grp["wr"] / grp["wt"]
    best = worst = None
    for slot, r in grp.iterrows():
        if r["n"] >= 3 and slot in by_pos:
            d = r["avg"] - by_pos[slot]
            if best is None or d > best[1]:
                best = (slot, d, r["avg"], r["n"])
            if worst is None or d < worst[1]:
                worst = (slot, d, r["avg"], r["n"])
    if best and best[1] >= 0.5:
        S.append(f"Recruits **{SLOT_NAMES[best[0]]}** well ({best[2]:.1f} vs "
                 f"{by_pos[best[0]]:.1f} in league, n={int(best[3])})")
    if worst and worst[1] <= -0.5:
        W.append(f"Struggles in **{SLOT_NAMES[worst[0]]}** ({worst[2]:.1f} vs "
                 f"{by_pos[worst[0]]:.1f} in league, n={int(worst[3])})")

    chronic = set()
    for c in cw["chronic"].dropna():
        chronic.update(x for x in c.split(", ") if x)
    if chronic:
        W.append("**Persistent formation gaps**: "
                 + ", ".join(SLOT_NAMES.get(g, g) for g in sorted(chronic))
                 + " left unaddressed across consecutive windows")

    hit = (cs["rating"] >= 5).mean()
    if hit >= 0.45:
        S.append(f"**Consistent hit rate**: {hit:.0%} of signings score ≥5/10")
    elif hit <= 0.25:
        W.append(f"**Low hit rate**: only {hit:.0%} of signings score ≥5/10")
    return S, W


def _strengths_weaknesses(cs, cw, crow):
    lg = crow["leagues"].split(", ")[0]
    lg_sdf = sdf_active[sdf_active["league"] == lg]
    if not lg_sdf.empty:
        lg_grp = (lg_sdf.assign(wr=lg_sdf["rating"] * lg_sdf["weight"])
                  .groupby("group").agg(wr=("wr", "sum"), wt=("weight", "sum")))
        by_pos = {slot: float(r["wr"] / r["wt"]) for slot, r in lg_grp.iterrows() if r["wt"] > 0}
    else:
        by_pos = {p["slot"]: p["avg_rating"] for p in rollups.get("by_position", [])
                  if p["avg_rating"] is not None}
    S, W = _compute_sw(cs, cw, crow, lg, by_pos)
    st.markdown("### 📋 Recruitment & selling report")
    a, b = st.columns(2)
    a.markdown("**💪 Strengths**\n\n" + ("\n".join(f"- {x}" for x in S)
               if S else "- _No standout strengths in range._"))
    b.markdown("**⚠️ Weaknesses**\n\n" + ("\n".join(f"- {x}" for x in W)
               if W else "- _No glaring weaknesses in range._"))


def _signing_card(col, title, row, good):
    with col:
        if row is None:
            col.info(f"**{title}**\n\nn/a")
            return
        col.markdown(f"**{'🟢' if good else '🔴'} {title}**")
        col.markdown(f"### {row['player']}")
        conf = "" if row["fee_confidence"] == "known" else " *(fee est.)*"
        fin_s = f"{row['financial']:.1f}" if pd.notna(row.get("financial")) else "—"
        war_s = f" · WAR {row['cumulative_impact']:.1f}" if pd.notna(row.get("cumulative_impact")) else ""
        col.markdown(
            f"{row['season_label']} {row['window']} · {SLOT_NAMES.get(row['group'], row['group'])} · `{row.get('spell_status', 'active')}`  \n"
            f"Fee {fmt_eur(row['fee_eur'])}{conf}"
            + (f" → sold {fmt_eur(row['sale_fee_eur'])}" if row["sold"] else "")
            + f"  \n**Composite {row['rating']}/10** *(Sport {row['sporting']:.1f} · Fin {fin_s}{war_s})*")


def _window_card(col, title, row, good):
    with col:
        if row is None:
            col.info(f"**{title}**\n\nn/a")
            return
        col.markdown(f"**{'🟢' if good else '🔴'} {title}**")
        col.markdown(f"### {row['season_label']} {row['window']}")
        probs = row["problems_addressed"] if good else row["problems_unaddressed"]
        sp_s = f"{row['sporting_rating']:.1f}" if pd.notna(row.get("sporting_rating")) else "—"
        fn_s = f"{row['financial_rating']:.1f}" if pd.notna(row.get("financial_rating")) else "—"
        col.markdown(
            f"{int(row['n_signings'])} signings · Form. {row['formation']}  \n"
            + (f"Addressed: {probs}  \n" if good and probs else "")
            + (f"Unaddressed: {probs}  \n" if (not good) and probs else "")
            + f"**Shrunk {row['window_rating_shrunk']}/10** *(Sport {sp_s} · Fin {fn_s})*")


def _overview(cs, lg):
    if cs.empty:
        return
    a, b = st.columns(2)
    ps = (cs.assign(
            wc=cs["rating"] * cs["weight"],
            ws=cs["sporting"] * cs["weight"],
            wf=cs["financial"].fillna(0) * cs["weight"],
            w_fin=cs["financial"].notna().astype(float) * cs["weight"],
          )
          .groupby(["season", "season_label"], as_index=False)
          .agg(wc=("wc", "sum"), ws=("ws", "sum"), wf=("wf", "sum"),
               weight=("weight", "sum"), w_fin=("w_fin", "sum"), signings=("rating", "size")))
    ps["Composite"] = ps["wc"] / ps["weight"]
    ps["Sporting"] = ps["ws"] / ps["weight"]
    ps["Financial"] = ps["wf"] / ps["w_fin"].where(ps["w_fin"] > 0)
    melted = ps.melt(id_vars=["season_label", "signings"],
                     value_vars=["Composite", "Sporting", "Financial"],
                     var_name="Axis", value_name="Score").dropna(subset=["Score"])
    a.markdown("**Dual-Axis rating trend by season**")
    a.altair_chart(alt.Chart(melted).mark_line(point=True).encode(
        x=alt.X("season_label:O", title="Season"),
        y=alt.Y("Score:Q", title="Rating /10", scale=alt.Scale(domain=[0, 10])),
        color=alt.Color("Axis:N", scale=alt.Scale(
            domain=["Composite", "Sporting", "Financial"],
            range=["#1f77b4", "#2ca02c", "#ff7f0e"])),
        tooltip=["season_label", "Axis", alt.Tooltip("Score:Q", format=".2f"), "signings"]),
        width="stretch")

    qdf = cs.dropna(subset=["sporting", "financial"]).copy()
    if not qdf.empty:
        b.markdown("**2D Transfer Map: Sporting Impact vs. Financial ROI**")
        x_ref = priors_sport.get(lg, 4.5)
        y_ref = priors_fin.get(lg, 4.7)
        pts = alt.Chart(qdf).mark_circle(opacity=0.75).encode(
            x=alt.X("sporting:Q", title="Sporting Impact /10", scale=alt.Scale(domain=[0, 10])),
            y=alt.Y("financial:Q", title="Financial ROI /10", scale=alt.Scale(domain=[0, 10])),
            size=alt.Size("fee_m:Q", title="Fee (€m)", scale=alt.Scale(range=[40, 400])),
            color=alt.Color("group:N", title="Slot"),
            tooltip=["player", "season_label", "group", "spell_status",
                     alt.Tooltip("fee_m:Q", title="Fee €m", format=".1f"),
                     alt.Tooltip("sporting:Q", title="Sporting", format=".2f"),
                     alt.Tooltip("financial:Q", title="Financial", format=".2f"),
                     alt.Tooltip("cumulative_impact:Q", title="Cum. WAR", format=".2f"),
                     alt.Tooltip("rating:Q", title="Composite", format=".2f")])
        vline = alt.Chart(pd.DataFrame({"x": [x_ref]})).mark_rule(strokeDash=[4, 4], color="#888").encode(x="x:Q")
        hline = alt.Chart(pd.DataFrame({"y": [y_ref]})).mark_rule(strokeDash=[4, 4], color="#888").encode(y="y:Q")
        b.altair_chart(pts + vline + hline, width="stretch")


def _signings_table_and_drilldown(cs, club_name: str):
    if cs.empty:
        st.info("No signings in selected cohort.")
        return
    cs_sorted = cs.sort_values("rating", ascending=False).reset_index(drop=True)
    cols = ["season_label", "window", "player", "age", "group", "spell_status", "stitched_loan",
            "fee_eur", "fee_confidence", "mv_at_purchase", "sold", "sale_fee_eur",
            "net_value_m", "seasons_evaluated", "loan_out_seasons", "injury_games_missed",
            "cumulative_impact", "rating", "sporting", "financial",
            "sc_avail", "sc_quality_z", "sc_asset_ret", "sc_mv_traj", "sc_purchase_eff"]
    avail_cols = [c for c in cols if c in cs_sorted.columns]
    show = cs_sorted[avail_cols].rename(columns={
        "season_label": "Season", "window": "Window", "player": "Player", "age": "Age",
        "group": "Pos", "spell_status": "Status", "stitched_loan": "Loan→Perm", "fee_eur": "Fee",
        "fee_confidence": "Fee conf.", "mv_at_purchase": "MV in", "sold": "Sold",
        "sale_fee_eur": "Sale fee", "net_value_m": "Net Val €m",
        "seasons_evaluated": "Szns", "loan_out_seasons": "Loan-outs",
        "injury_games_missed": "Inj. games", "cumulative_impact": "Cum. WAR",
        "rating": "Composite", "sporting": "Sporting", "financial": "Financial",
        "sc_avail": "Avail", "sc_quality_z": "Qual z", "sc_asset_ret": "Asset ret",
        "sc_mv_traj": "MV traj", "sc_purchase_eff": "Buy eff"})

    top_bar = st.columns([4, 1])
    top_bar[0].caption("💡 **Click any row** in the table below (or use the dropdown) to inspect its season-by-season Spell Timeline.")
    top_bar[1].download_button(
        "📥 Download CSV", _csv_bytes(cs_sorted),
        file_name=f"{club_name.lower().replace(' ', '_')}_signings.csv",
        mime="text/csv",
    )

    ev = st.dataframe(
        show, width="stretch", hide_index=True,
        on_select="rerun", selection_mode="single-row",
        column_config={
            "Fee": st.column_config.NumberColumn(format="€%d"),
            "MV in": st.column_config.NumberColumn(format="€%d"),
            "Sale fee": st.column_config.NumberColumn(format="€%d"),
            "Net Val €m": st.column_config.NumberColumn(format="€%.1fm"),
            "Cum. WAR": st.column_config.NumberColumn(format="%.2f"),
            "Composite": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
            "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
            "Financial": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        },
    )

    st.markdown("---")
    st.markdown("#### 🔍 Player Spell Timeline Drill-Down")
    sel_rows = ev.selection.rows if (ev and hasattr(ev, "selection") and ev.selection.rows) else []
    labels = [
        f"{r['player']} ({r['season_label']} {r['window']} · {r['group']} · {r['rating']:.2f}/10)"
        for _, r in cs_sorted.iterrows()
    ]
    default_idx = int(sel_rows[0]) if sel_rows else 0
    pick_idx = st.selectbox("Selected signing", range(len(labels)), index=default_idx,
                            format_func=lambda i: labels[i])
    _render_spell_timeline(cs_sorted.iloc[pick_idx])


def _windows_tab(cw, rated_w):
    tl = rated_w.sort_values("order")
    if not tl.empty:
        st.markdown("**Window Composite ratings over time** (shrunk toward club level)")
        st.altair_chart(alt.Chart(tl).mark_bar().encode(
            x=alt.X("order:O", axis=alt.Axis(labels=False, title="Window (time →)")),
            y=alt.Y("window_rating_shrunk:Q", title="Shrunk Composite /10", scale=alt.Scale(domain=[0, 10])),
            color=alt.Color("window:N", title="Window"),
            tooltip=["season_label", "window", "is_mature", "formation", "n_signings",
                     alt.Tooltip("window_rating:Q", title="Composite", format=".2f"),
                     alt.Tooltip("sporting_rating:Q", title="Sporting", format=".2f"),
                     alt.Tooltip("financial_rating:Q", title="Financial", format=".2f"),
                     alt.Tooltip("selling_score:Q", title="Selling", format=".2f"),
                     "problems_addressed", "problems_unaddressed"]), width="stretch")
    show = cw.sort_values("order")[[
        "season_label", "window", "is_mature", "formation", "n_signings",
        "window_rating", "sporting_rating", "financial_rating", "window_rating_shrunk",
        "net_value_m", "n_sales", "sales_revenue_m", "bosman_leakage_m", "selling_score",
        "problem_resolution", "window_grade"]].rename(columns={
            "season_label": "Season", "window": "Window", "is_mature": "Mature",
            "formation": "Form.", "n_signings": "N", "window_rating": "Composite",
            "sporting_rating": "Sporting", "financial_rating": "Financial",
            "window_rating_shrunk": "Shrunk", "net_value_m": "Net Val €m",
            "n_sales": "Sales", "sales_revenue_m": "Sales €m",
            "bosman_leakage_m": "Bosman €m", "selling_score": "Selling",
            "problem_resolution": "Prob.res", "window_grade": "Grade"})
    st.dataframe(show, width="stretch", hide_index=True)


def _trading_and_outbound_tab(cs, co, cb, crow):
    sales_rev_m = round(co["fee_eur"].sum() / 1e6, 1) if not co.empty else 0.0
    leak_rev_m = round(cb["mv_lost_eur"].sum() / 1e6, 1) if not cb.empty else 0.0
    acad_rev_m = (round(co.loc[co["is_academy"], "fee_eur"].sum() / 1e6, 1)
                  if (not co.empty and "is_academy" in co.columns) else 0.0)
    m = st.columns(5)
    m[0].metric("Permanent sales", f"€{sales_rev_m:.1f}m",
                help=f"{len(co)} disclosed market sales in selected cohort")
    prem = crow.get("sale_premium_pct")
    m[1].metric("Sale premium vs MV", f"{prem:+.1f}%" if pd.notna(prem) else "—",
                help="Total realized fees vs total Transfermarkt MV at departure.")
    m[2].metric("Homegrown / pre-19 sales", f"€{acad_rev_m:.1f}m",
                help="Sales of confirmed academy promotions plus players aged ≤ 23 with no paid arrival since 2019/20.")
    m[3].metric("Prime Bosman leaks", f"€{leak_rev_m:.1f}m",
                help=f"{len(cb)} prime players (age ≤ 29, MV ≥ €2m) lost for free.")
    m[4].metric("Selling Execution", f"{crow.get('selling_score_shrunk')}/10"
                if pd.notna(crow.get("selling_score_shrunk")) else "—")

    st.markdown("#### 1. Tracked Signing Resales (Bought & Resold P&L)")
    sold_all = cs[cs["sold"]].copy()
    sold = sold_all[sold_all["fee_eur"].notna() & sold_all["sale_fee_eur"].notna()].copy()
    if not sold.empty:
        sold["profit_m"] = sold["sale_m"] - sold["fee_m"]
        st.altair_chart(alt.Chart(sold).mark_bar().encode(
            x=alt.X("profit_m:Q", title="Profit on resale (€m)"),
            y=alt.Y("player:N", sort="-x", title=None),
            color=alt.condition(alt.datum.profit_m >= 0, alt.value("#2e7d32"), alt.value("#c62828")),
            tooltip=["player", "season_label",
                     alt.Tooltip("fee_m:Q", title="Bought €m", format=".1f"),
                     alt.Tooltip("sale_m:Q", title="Sold €m", format=".1f"),
                     alt.Tooltip("profit_m:Q", title="Profit €m", format=".1f"),
                     alt.Tooltip("financial:Q", title="Financial ROI", format=".2f")]), width="stretch")
    else:
        st.info("No tracked permanent signings with both buy and sale fees disclosed.")

    st.markdown("#### 2. All Permanent Outbound Sales (vs Market Value at Exit)")
    if not co.empty:
        co_s = co.sort_values("fee_eur", ascending=False)[[
            "season_label", "window", "name", "group", "age", "to_club",
            "fee_eur", "mv_at_sale", "vs_mv_eur", "is_academy", "sale_score"
        ]].rename(columns={
            "season_label": "Season", "window": "Window", "name": "Player",
            "group": "Pos", "age": "Age", "to_club": "Sold to",
            "fee_eur": "Sale fee", "mv_at_sale": "MV at exit",
            "vs_mv_eur": "vs MV", "is_academy": "Homegrown/Pre-19", "sale_score": "Exec /10"})
        st.dataframe(co_s, width="stretch", hide_index=True, column_config={
            "Sale fee": st.column_config.NumberColumn(format="€%d"),
            "MV at exit": st.column_config.NumberColumn(format="€%d"),
            "vs MV": st.column_config.NumberColumn(format="€%d"),
            "Exec /10": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f")})
    else:
        st.info("No disclosed outbound sales in period.")

    st.markdown("#### 3. Prime-Age Bosman / Free-Exit Leakage (Age ≤ 29, MV ≥ €2m)")
    if not cb.empty:
        cb_s = cb.sort_values("mv_lost_eur", ascending=False)[[
            "season_label", "window", "name", "group", "age", "to_club", "mv_lost_eur"
        ]].rename(columns={
            "season_label": "Season", "window": "Window", "name": "Player",
            "group": "Pos", "age": "Age", "to_club": "Joined", "mv_lost_eur": "MV lost"})
        st.dataframe(cb_s, width="stretch", hide_index=True, column_config={
            "MV lost": st.column_config.NumberColumn(format="€%d")})
    else:
        st.success("Zero prime-age Bosman leaks (MV ≥ €2m, age ≤ 29) in this period.")


def _loans_tab(cl):
    if cl.empty:
        st.info("No standalone (non-converting) incoming loans scored for this club in selected cohort.")
        return
    m = st.columns(3)
    m[0].metric("Standalone loans", len(cl))
    m[1].metric("Avg Loan Rating", f"{cl['rating'].mean():.2f}/10")
    m[2].metric("Avg Loan Sporting", f"{cl['sporting'].mean():.2f}/10")
    show = cl.sort_values("rating", ascending=False)[[
        "season_label", "window", "player", "group", "from_club",
        "fee_eur", "mv_at_purchase", "injury_games_missed",
        "rating", "sporting", "loan_eff", "sc_avail", "sc_quality_z"
    ]].rename(columns={
        "season_label": "Season", "window": "Window", "player": "Player",
        "group": "Pos", "from_club": "Loaned from", "fee_eur": "Loan fee",
        "mv_at_purchase": "MV", "injury_games_missed": "Inj g",
        "rating": "Loan Rating", "sporting": "Sporting", "loan_eff": "Loan Eff",
        "sc_avail": "Avail", "sc_quality_z": "Qual z"})
    st.dataframe(show, width="stretch", hide_index=True, column_config={
        "Loan fee": st.column_config.NumberColumn(format="€%d"),
        "MV": st.column_config.NumberColumn(format="€%d"),
        "Loan Rating": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Loan Eff": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f")})
    st.caption("Dedicated track for non-converting incoming loans (loans that convert permanently are stitched into the permanent Signings tab).")


def _problems_tab(cid):
    psum = appdata.club_problem_summary(wdf_active, cid)
    m = st.columns(3)
    m[0].metric("Problem-positions flagged", psum["flagged"])
    m[1].metric("Addressed via signings/incumbents", psum["addressed"])
    m[2].metric("Chronic (left unaddressed)", psum["chronic"])
    st.caption("Formation is inferred from all-comp prior-season minutes (`4-3-3`, `4-4-2`, `4-3-1-2`, `3-5-2`, `3-4-2-1`), "
               "with 50% injury denominator relief so mid-season-injured incumbents aren't falsely flagged.")
    sub = wdf_active[(wdf_active["club_id"] == cid) & (wdf_active["problems"] != "")].sort_values("order")
    pr = sub[["season_label", "window", "formation", "problems", "problems_addressed",
              "problems_unaddressed", "chronic"]].rename(columns={
                  "season_label": "Season", "window": "Window", "formation": "Formation",
                  "problems": "Flagged", "problems_addressed": "Addressed",
                  "problems_unaddressed": "Unaddressed", "chronic": "Chronic"})
    # A plain if/else, not a conditional expression: Streamlit "magic" st.write()s any
    # bare non-call expression, which crashed in st.help on Python 3.14/Streamlit 1.68.
    if pr.empty:
        st.info("No flagged problem positions in range.")
    else:
        st.dataframe(pr, width="stretch", hide_index=True)


def _byposition_tab(cs):
    if cs.empty:
        return
    grp = (cs.assign(
            wc=cs["rating"] * cs["weight"],
            ws=cs["sporting"] * cs["weight"],
            wf=cs["financial"].fillna(0) * cs["weight"],
            w_fin=cs["financial"].notna().astype(float) * cs["weight"],
           )
           .groupby("group", as_index=False)
           .agg(signings=("rating", "size"), wc=("wc", "sum"), ws=("ws", "sum"),
                wf=("wf", "sum"), weight=("weight", "sum"), w_fin=("w_fin", "sum"),
                spend_m=("fee_m", "sum")))
    grp["Composite"] = (grp["wc"] / grp["weight"]).round(2)
    grp["Sporting"] = (grp["ws"] / grp["weight"]).round(2)
    # .where() keeps float dtype (NaN, not pd.NA): pandas 3 can't round an object column holding pd.NA
    grp["Financial"] = (grp["wf"] / grp["w_fin"].where(grp["w_fin"] > 0)).round(2)
    grp["spend_m"] = grp["spend_m"].round(1)
    grp["position"] = grp["group"].map(SLOT_NAMES)
    order = list(SLOT_NAMES.values())
    a, b = st.columns(2)
    a.markdown("**Sporting vs. Financial rating by position**")
    m = grp.melt(id_vars=["position", "signings"], value_vars=["Sporting", "Financial"],
                 var_name="Axis", value_name="Score").dropna(subset=["Score"])
    a.altair_chart(alt.Chart(m).mark_bar().encode(
        x=alt.X("position:N", sort=order, title=None),
        xOffset="Axis:N",
        y=alt.Y("Score:Q", title="Rating /10", scale=alt.Scale(domain=[0, 10])),
        color=alt.Color("Axis:N", scale=alt.Scale(
            domain=["Sporting", "Financial"], range=["#2ca02c", "#ff7f0e"])),
        tooltip=["position", "Axis", "Score", "signings"]), width="stretch")
    b.markdown("**Spend by position**")
    b.altair_chart(alt.Chart(grp).mark_bar().encode(
        x=alt.X("position:N", sort=order, title=None),
        y=alt.Y("spend_m:Q", title="Spend (€m)"), color=alt.Color("position:N", legend=None),
        tooltip=["position", alt.Tooltip("spend_m:Q", format=".1f"), "signings"]), width="stretch")


# ============================================ DEAL & WINDOW EXPLORER (NEW) ===
def render_explorer():
    badge = " · *(Mature ≤23/24 only)*" if mature_only else ""
    st.subheader(f"🔎 Global Deal & Window Explorer{badge}")
    st.caption(
        "Search any player or club across all 7 European leagues, filter by age, fee, position, "
        "or deal status, and click any signing row to inspect its season-by-season Spell Timeline."
    )

    tabs = st.tabs([
        f"🎯 Permanent Signings ({len(sdf_active):,})",
        f"🪟 Transfer Windows ({int((wdf_active['n_signings'] > 0).sum()):,})",
        f"🤝 Standalone Loans ({len(ldf_active):,})",
        f"💷 Outbound Sales & Leaks ({len(odf_active):,})",
    ])

    # ---- Tab 1: Permanent Signings Finder ----
    with tabs[0]:
        f1, f2, f3, f4 = st.columns([2, 2, 2, 2])
        q_txt = f1.text_input("Search player or club", placeholder="e.g. Olise, Gyökeres, Arsenal…")
        lg_opts = [lg.code for lg in config.LEAGUES]
        lg_sel = f2.multiselect("League", lg_opts, format_func=lambda c: LEAGUE_NAME.get(c, c))
        pos_sel = f3.multiselect("Position", list(config.SLOTS), format_func=lambda g: f"{g} ({SLOT_NAMES[g]})")
        sort_map = {
            "Best Composite ↓": ("rating", False),
            "Highest Cum. WAR ↓": ("cumulative_impact", False),
            "Best Sporting ↓": ("sporting", False),
            "Best Financial ROI ↓": ("financial", False),
            "Highest Net Value ↓": ("net_value_m", False),
            "Biggest Flops (Composite ↑)": ("rating", True),
            "Highest Fee ↓": ("fee_m", False),
        }
        sort_choice = f4.selectbox("Sort by", list(sort_map))

        f5, f6, f7, f8 = st.columns([2, 2, 2, 2])
        age_min, age_max = f5.slider("Age at signing", 18, 40, (18, 40))
        max_fee_val = int(max(100.0, float(sdf_active["fee_m"].max()) + 1.0)) if not sdf_active.empty else 150
        fee_min, fee_max = f6.slider("Transfer fee (€m)", 0, max_fee_val, (0, max_fee_val))
        min_szns = f7.slider("Min. seasons evaluated", 1, 7, 1)
        deal_filter = f8.selectbox("Deal filter", [
            "All permanent deals",
            "Free transfers (€0)",
            "Paid deals (≥ €20m)",
            "Loan→Permanent stitched",
            "Sold / resold deals",
        ])

        sub = sdf_active.copy()
        if q_txt.strip():
            pat = q_txt.strip()
            sub = sub[
                sub["player"].str.contains(pat, case=False, na=False)
                | sub["club"].str.contains(pat, case=False, na=False)
            ]
        if lg_sel:
            sub = sub[sub["league"].isin(lg_sel)]
        if pos_sel:
            sub = sub[sub["group"].isin(pos_sel)]
        if "age" in sub.columns and (age_min > 18 or age_max < 40):
            sub = sub[sub["age"].between(age_min, age_max)]
        if fee_min > 0 or fee_max < max_fee_val:
            sub = sub[sub["fee_m"].between(fee_min, fee_max)]
        if min_szns > 1:
            sub = sub[sub["seasons_evaluated"] >= min_szns]
        if deal_filter == "Free transfers (€0)":
            sub = sub[sub["is_free"] == True]
        elif deal_filter == "Paid deals (≥ €20m)":
            sub = sub[sub["fee_m"] >= 20.0]
        elif deal_filter == "Loan→Permanent stitched":
            sub = sub[sub["stitched_loan"] == True]
        elif deal_filter == "Sold / resold deals":
            sub = sub[sub["sold"] == True]

        scol, asc = sort_map[sort_choice]
        sub = sub.sort_values(scol, ascending=asc, na_position="last").reset_index(drop=True)

        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric("Matching deals", f"{len(sub):,}")
        k2.metric("Mean Composite", f"{sub['rating'].mean():.2f}/10" if not sub.empty else "—")
        k3.metric("Mean Sporting", f"{sub['sporting'].mean():.2f}/10" if not sub.empty else "—")
        k4.metric("Mean Financial", f"{sub['financial'].mean():.2f}/10" if not sub.empty else "—")
        k5.metric("Hit rate (≥5)", f"{(sub['rating'] >= 5).mean() * 100:.0f}%" if not sub.empty else "—")
        nv_tot = sub["net_value_eur"].dropna().sum() if not sub.empty else 0.0
        k6.metric("Net value sum", fmt_eur(nv_tot, signed=True))

        if sub.empty:
            st.info("No deals match the current filters.")
        else:
            disp_df = sub.head(300).copy()
            disp_df["League"] = disp_df["league"].map(LEAGUE_NAME).fillna(disp_df["league"])
            bar_cols = st.columns([4, 1])
            bar_cols[0].caption(
                f"Showing top **{len(disp_df):,}** of **{len(sub):,}** matches. "
                "💡 **Click any row** to open that signing's Spell Timeline below."
            )
            bar_cols[1].download_button(
                "📥 Export matches CSV", _csv_bytes(sub),
                file_name="filtered_signings.csv", mime="text/csv",
            )
            tcols = ["player", "club", "League", "season_label", "window", "age", "group",
                     "spell_status", "fee_eur", "sale_fee_eur", "net_value_m",
                     "seasons_evaluated", "injury_games_missed", "cumulative_impact",
                     "rating", "sporting", "financial"]
            tcols = [c for c in tcols if c in disp_df.columns]
            ev_exp = st.dataframe(
                disp_df[tcols].rename(columns={
                    "player": "Player", "club": "Club", "season_label": "Season",
                    "window": "Window", "age": "Age", "group": "Pos",
                    "spell_status": "Status", "fee_eur": "Fee", "sale_fee_eur": "Sale fee",
                    "net_value_m": "Net Val €m", "seasons_evaluated": "Szns",
                    "injury_games_missed": "Inj g", "cumulative_impact": "Cum. WAR",
                    "rating": "Composite", "sporting": "Sporting", "financial": "Financial",
                }),
                width="stretch", hide_index=True,
                on_select="rerun", selection_mode="single-row",
                column_config={
                    "Fee": st.column_config.NumberColumn(format="€%d"),
                    "Sale fee": st.column_config.NumberColumn(format="€%d"),
                    "Net Val €m": st.column_config.NumberColumn(format="€%.1fm"),
                    "Cum. WAR": st.column_config.NumberColumn(format="%.2f"),
                    "Composite": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Financial": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                },
            )
            sel_r = ev_exp.selection.rows if (ev_exp and hasattr(ev_exp, "selection") and ev_exp.selection.rows) else [0]
            st.markdown("---")
            st.markdown("#### 🔍 Selected Signing Spell Timeline")
            _render_spell_timeline(disp_df.iloc[int(sel_r[0])])

    # ---- Tab 2: Cross-League Transfer Windows Leaderboard ----
    with tabs[1]:
        wc1, wc2, wc3, wc4 = st.columns([2, 2, 2, 2])
        wq_txt = wc1.text_input("Filter club", placeholder="e.g. Bologna, Napoli, Ajax, Chelsea…")
        wlg_sel = wc2.multiselect("Window league", [lg.code for lg in config.LEAGUES],
                                  format_func=lambda c: LEAGUE_NAME.get(c, c))
        wmin_n = wc3.slider("Min. signings in window", 1, 12, 3)
        wsort_map = {
            "Best Windows (±vs League Excess ↓)": ("window_excess", False),
            "Best Windows (Shrunk Composite ↓)": ("window_rating_shrunk", False),
            "Best Sporting Windows ↓": ("sporting_rating", False),
            "Best Financial Windows ↓": ("financial_rating", False),
            "Best Strategy Grade ↓": ("window_grade", False),
            "Worst Windows (±vs League Excess ↑)": ("window_excess", True),
        }
        wsort_pick = wc4.selectbox("Rank windows by", list(wsort_map))

        wsub = wdf_active[wdf_active["n_signings"] >= wmin_n].dropna(subset=["window_rating_shrunk"]).copy()
        if wq_txt.strip():
            wsub = wsub[wsub["club"].str.contains(wq_txt.strip(), case=False, na=False)]
        if wlg_sel:
            wsub = wsub[wsub["league"].isin(wlg_sel)]
        wcol, wasc = wsort_map[wsort_pick]
        wsub = wsub.sort_values(wcol, ascending=wasc, na_position="last").reset_index(drop=True)
        wsub["League"] = wsub["league"].map(LEAGUE_NAME).fillna(wsub["league"])

        if wsub.empty:
            st.info("No windows match the current filters.")
        else:
            wdisp = wsub.head(200).copy()
            st.caption(f"Showing **{len(wdisp)}** of **{len(wsub)}** windows. 💡 **Click any window row** to view all its signings below.")
            ev_w = st.dataframe(
                wdisp[[
                    "club", "League", "season_label", "window", "is_mature", "formation",
                    "n_signings", "window_excess", "window_rating_shrunk", "window_rating",
                    "sporting_rating", "financial_rating", "selling_score", "net_value_m",
                    "problem_resolution", "window_grade",
                ]].rename(columns={
                    "club": "Club", "season_label": "Season", "window": "Window",
                    "is_mature": "Mature", "formation": "Form.", "n_signings": "N",
                    "window_excess": "±vs Lg", "window_rating_shrunk": "Shrunk",
                    "window_rating": "Raw Comp", "sporting_rating": "Sporting",
                    "financial_rating": "Financial", "selling_score": "Selling",
                    "net_value_m": "Net Val €m", "problem_resolution": "Prob.res",
                    "window_grade": "Grade",
                }),
                width="stretch", hide_index=True,
                on_select="rerun", selection_mode="single-row",
                column_config={
                    "±vs Lg": st.column_config.NumberColumn(format="%+.3f"),
                    "Shrunk": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Financial": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Net Val €m": st.column_config.NumberColumn(format="€%.1fm"),
                },
            )
            wsel = ev_w.selection.rows if (ev_w and hasattr(ev_w, "selection") and ev_w.selection.rows) else [0]
            picked_w = wdisp.iloc[int(wsel[0])]
            wsigs = sdf_active[
                (sdf_active["club_id"] == picked_w["club_id"])
                & (sdf_active["season"] == picked_w["season"])
                & (sdf_active["window"] == picked_w["window"])
            ].sort_values("rating", ascending=False)
            st.markdown(
                f"#### 🪟 Signings in {picked_w['club']} — {picked_w['season_label']} {picked_w['window']} "
                f"(Shrunk {picked_w['window_rating_shrunk']}/10, ±vs Lg {picked_w['window_excess']:+.3f})"
            )
            if not wsigs.empty:
                st.dataframe(
                    wsigs[["player", "age", "group", "spell_status", "fee_eur", "sale_fee_eur",
                           "net_value_m", "cumulative_impact", "rating", "sporting", "financial"]].rename(columns={
                               "player": "Player", "age": "Age", "group": "Pos",
                               "spell_status": "Status", "fee_eur": "Fee", "sale_fee_eur": "Sale fee",
                               "net_value_m": "Net Val €m", "cumulative_impact": "Cum. WAR",
                               "rating": "Composite", "sporting": "Sporting", "financial": "Financial",
                           }),
                    width="stretch", hide_index=True,
                    column_config={
                        "Fee": st.column_config.NumberColumn(format="€%d"),
                        "Sale fee": st.column_config.NumberColumn(format="€%d"),
                        "Net Val €m": st.column_config.NumberColumn(format="€%.1fm"),
                        "Composite": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                        "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                        "Financial": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    },
                )

    # ---- Tab 3: Standalone Loans Explorer ----
    with tabs[2]:
        if ldf_active.empty:
            st.info("No standalone loans in selected cohort.")
        else:
            lc1, lc2, lc3 = st.columns(3)
            lq = lc1.text_input("Search loanee or club", placeholder="e.g. Cancelo, Savinho, Girona…")
            llg = lc2.multiselect("Loan league", [lg.code for lg in config.LEAGUES],
                                  format_func=lambda c: LEAGUE_NAME.get(c, c))
            lsort = lc3.selectbox("Sort loans by", ["Best Loan Rating ↓", "Best Sporting ↓", "Worst Loans ↑"])
            lsub = ldf_active.copy()
            if lq.strip():
                lsub = lsub[
                    lsub["player"].str.contains(lq.strip(), case=False, na=False)
                    | lsub["club"].str.contains(lq.strip(), case=False, na=False)
                ]
            if llg:
                lsub = lsub[lsub["league"].isin(llg)]
            if lsort == "Best Sporting ↓":
                lsub = lsub.sort_values("sporting", ascending=False)
            elif lsort == "Worst Loans ↑":
                lsub = lsub.sort_values("rating", ascending=True)
            else:
                lsub = lsub.sort_values("rating", ascending=False)
            lsub["League"] = lsub["league"].map(LEAGUE_NAME).fillna(lsub["league"])
            st.dataframe(
                lsub.head(250)[[
                    "player", "club", "League", "season_label", "window", "group",
                    "from_club", "fee_eur", "mv_at_purchase", "rating", "sporting", "loan_eff"
                ]].rename(columns={
                    "player": "Player", "club": "Club", "season_label": "Season",
                    "window": "Window", "group": "Pos", "from_club": "Loaned from",
                    "fee_eur": "Loan fee", "mv_at_purchase": "MV", "rating": "Loan Rating",
                    "sporting": "Sporting", "loan_eff": "Loan Eff",
                }),
                width="stretch", hide_index=True,
                column_config={
                    "Loan fee": st.column_config.NumberColumn(format="€%d"),
                    "MV": st.column_config.NumberColumn(format="€%d"),
                    "Loan Rating": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                    "Loan Eff": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                },
            )

    # ---- Tab 4: Outbound Sales & Prime Bosman Leaks ----
    with tabs[3]:
        oc1, oc2 = st.columns(2)
        oq = oc1.text_input("Search player or selling club", placeholder="e.g. Bellingham, Mbappé, Benfica…")
        omode = oc2.radio("Outbound view", ["Paid Market Sales", "Prime Bosman Leaks (Age ≤ 29)"], horizontal=True)
        if omode == "Paid Market Sales" and not odf_active.empty:
            osub = odf_active.copy()
            if oq.strip():
                osub = osub[
                    osub["name"].str.contains(oq.strip(), case=False, na=False)
                    | osub["club"].str.contains(oq.strip(), case=False, na=False)
                ]
            osub["League"] = osub["league"].map(LEAGUE_NAME).fillna(osub["league"])
            osub = osub.sort_values("fee_eur", ascending=False)
            st.dataframe(
                osub.head(250)[[
                    "name", "club", "League", "season_label", "window", "age", "group",
                    "to_club", "fee_eur", "mv_at_sale", "vs_mv_eur", "is_academy", "sale_score"
                ]].rename(columns={
                    "name": "Player", "club": "Seller", "season_label": "Season",
                    "window": "Window", "age": "Age", "group": "Pos", "to_club": "Buyer",
                    "fee_eur": "Sale fee", "mv_at_sale": "MV at exit", "vs_mv_eur": "vs MV",
                    "is_academy": "Homegrown/Pre-19", "sale_score": "Exec /10",
                }),
                width="stretch", hide_index=True,
                column_config={
                    "Sale fee": st.column_config.NumberColumn(format="€%d"),
                    "MV at exit": st.column_config.NumberColumn(format="€%d"),
                    "vs MV": st.column_config.NumberColumn(format="€%d"),
                    "Exec /10": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
                },
            )
        elif omode.startswith("Prime") and not bdf_active.empty:
            bsub = bdf_active.copy()
            if oq.strip():
                bsub = bsub[
                    bsub["name"].str.contains(oq.strip(), case=False, na=False)
                    | bsub["club"].str.contains(oq.strip(), case=False, na=False)
                ]
            bsub["League"] = bsub["league"].map(LEAGUE_NAME).fillna(bsub["league"])
            bsub = bsub.sort_values("mv_lost_eur", ascending=False)
            st.dataframe(
                bsub.head(250)[[
                    "name", "club", "League", "season_label", "window", "age", "group",
                    "to_club", "mv_lost_eur"
                ]].rename(columns={
                    "name": "Player", "club": "Club Left", "season_label": "Season",
                    "window": "Window", "age": "Age", "group": "Pos",
                    "to_club": "Joined", "mv_lost_eur": "Forgone MV",
                }),
                width="stretch", hide_index=True,
                column_config={"Forgone MV": st.column_config.NumberColumn(format="€%d")},
            )


# ====================================================== LEAGUE LEADERBOARD ==
def _quadrant_chart(sub, use_excess: bool = True):
    """2D Club Recruitment Quadrant (Within-League Excess or Raw Shrunk, respecting Mature toggle)."""
    if use_excess:
        xcol = "mature_sporting_excess" if mature_only else "sporting_excess"
        ycol = "mature_financial_excess" if mature_only else "financial_excess"
        scol = "mature_excess" if mature_only else "rating_excess"
    else:
        xcol = "mature_sporting_shrunk" if mature_only else "sporting_shrunk"
        ycol = "mature_financial_shrunk" if mature_only else "financial_shrunk"
        scol = "mature_rating_shrunk" if mature_only else "rating_shrunk"

    # Graceful fallback if loading an older rollups.json without mature_*_excess
    if xcol not in sub.columns or sub[xcol].isna().all():
        xcol = "sporting_excess" if use_excess else "sporting_shrunk"
        ycol = "financial_excess" if use_excess else "financial_shrunk"
        scol = "rating_excess" if use_excess else "rating_shrunk"

    q = sub.dropna(subset=[xcol, ycol]).copy()
    if q.empty:
        return None
    x_mid = 0.0 if use_excess else float(q[xcol].median())
    y_mid = 0.0 if use_excess else float(q[ycol].median())
    pad = 0.15 if use_excess else 0.35
    x_min, x_max = float(q[xcol].min()) - pad, float(q[xcol].max()) + pad
    y_min, y_max = float(q[ycol].min()) - pad, float(q[ycol].max()) + pad

    x_title = "Sporting Excess (± vs League) →" if use_excess else "Sporting Impact (shrunk /10) →"
    y_title = "Financial Excess (± vs League) →" if use_excess else "Financial ROI (shrunk /10) →"
    n_col = "mature_n" if mature_only else "n_signings"

    pts = alt.Chart(q).mark_circle(opacity=0.8).encode(
        x=alt.X(f"{xcol}:Q", title=x_title, scale=alt.Scale(domain=[x_min, x_max])),
        y=alt.Y(f"{ycol}:Q", title=y_title, scale=alt.Scale(domain=[y_min, y_max])),
        color=alt.Color("League:N"),
        size=alt.Size(f"{n_col}:Q", title="Signings", scale=alt.Scale(range=[50, 380])),
        tooltip=["club", "League", n_col,
                 alt.Tooltip(f"{scol}:Q", title="Score", format="+.3f" if use_excess else ".2f"),
                 alt.Tooltip(f"{xcol}:Q", title="Sporting", format="+.3f" if use_excess else ".2f"),
                 alt.Tooltip(f"{ycol}:Q", title="Financial", format="+.3f" if use_excess else ".2f"),
                 alt.Tooltip("selling_score_shrunk:Q", title="Selling", format=".2f"),
                 alt.Tooltip("net_value_m:Q", title="Net Val €m", format=".1f")])

    top_ids = set(q.nlargest(8, scol)["club_id"]) | \
              set(q.nlargest(4, xcol)["club_id"]) | \
              set(q.nlargest(4, ycol)["club_id"]) | \
              set(q.nsmallest(4, scol)["club_id"])
    lbl = alt.Chart(q[q["club_id"].isin(top_ids)]).mark_text(
        align="left", dx=7, dy=-4, fontSize=11
    ).encode(x=f"{xcol}:Q", y=f"{ycol}:Q", text="club:N")

    vline = alt.Chart(pd.DataFrame({"x": [x_mid]})).mark_rule(strokeDash=[4, 4], color="#777").encode(x="x:Q")
    hline = alt.Chart(pd.DataFrame({"y": [y_mid]})).mark_rule(strokeDash=[4, 4], color="#777").encode(y="y:Q")
    return (pts + vline + hline + lbl).properties(height=420)


def _board_chart(sub, sort_col: str, axis_label: str, n=25, color_league=True):
    top = sub.dropna(subset=[sort_col]).sort_values(sort_col, ascending=False).head(n)
    base = alt.Chart(top)
    color = alt.Color("League:N", legend=None) if color_league else alt.value("#4c78a8")
    bars = base.mark_bar().encode(
        x=alt.X(f"{sort_col}:Q", title=axis_label),
        y=alt.Y("club:N", sort="-x", title=None), color=color,
        tooltip=["club", "League", "n_signings",
                 alt.Tooltip("rating_excess:Q", title="± vs League", format="+.3f"),
                 alt.Tooltip("rating_shrunk:Q", title="Composite", format=".2f"),
                 alt.Tooltip("sporting_shrunk:Q", title="Sporting", format=".2f"),
                 alt.Tooltip("financial_shrunk:Q", title="Financial", format=".2f"),
                 alt.Tooltip("selling_score_shrunk:Q", title="Selling", format=".2f"),
                 alt.Tooltip("net_value_m:Q", title="Net Val €m", format=".1f")])
    if sort_col == "rating_shrunk":
        err = base.mark_rule(color="#444").encode(y=alt.Y("club:N", sort="-x"), x="lo:Q", x2="hi:Q")
        return bars + err
    return bars


def _board_table(sub, sort_col: str, within_rank=False, use_excess=False):
    t = sub.dropna(subset=[sort_col]).sort_values(sort_col, ascending=False).copy()
    t.insert(0, "#", range(1, len(t) + 1))
    t["95% CI"] = t.apply(lambda r: f"{r['lo']:.1f}–{r['hi']:.1f}"
                          if pd.notna(r["lo"]) else "—", axis=1)
    if within_rank:
        rlo_col, rhi_col = "league_rank_lo", "league_rank_hi"
    elif use_excess:
        rlo_col, rhi_col = "excess_rank_lo", "excess_rank_hi"
    else:
        rlo_col, rhi_col = "rank_lo", "rank_hi"
    t["Rank CI"] = t.apply(lambda r: f"{int(r[rlo_col])}–{int(r[rhi_col])}"
                           if pd.notna(r.get(rlo_col)) else "—", axis=1)
    n_col = "mature_n" if mature_only else "n_signings"
    c_col = "mature_rating_shrunk" if mature_only else "rating_shrunk"
    s_col = "mature_sporting_shrunk" if mature_only else "sporting_shrunk"
    f_col = "mature_financial_shrunk" if mature_only else "financial_shrunk"
    e_col = "mature_excess" if mature_only else "rating_excess"
    tw_col = "mature_total_window_score" if (mature_only and "mature_total_window_score" in t.columns) else "total_window_score"
    nv_col = "mature_net_value_m" if (mature_only and "mature_net_value_m" in t.columns) else "net_value_m"
    hr_col = "mature_hit_rate_pct" if (mature_only and "mature_hit_rate_pct" in t.columns) else "hit_rate_pct"

    cols = ["#", "club", "League", n_col, e_col, c_col, s_col, f_col,
            "selling_score_shrunk", tw_col, "95% CI", "Rank CI",
            nv_col, "bosman_leakage_m", hr_col]
    t_disp = t[cols].rename(columns={
        "club": "Club", n_col: "N", e_col: "±vs Lg", c_col: "Composite",
        s_col: "Sporting", f_col: "Financial", "selling_score_shrunk": "Selling",
        tw_col: "Total Win", nv_col: "Net Val €m",
        "bosman_leakage_m": "Bosman €m", hr_col: "Hit rate"})
    st.dataframe(t_disp, width="stretch", hide_index=True, column_config={
        "±vs Lg": st.column_config.NumberColumn(format="%+.3f"),
        "Composite": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Sporting": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Financial": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Selling": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Total Win": st.column_config.ProgressColumn(min_value=0, max_value=10, format="%.2f"),
        "Net Val €m": st.column_config.NumberColumn(format="€%.1fm"),
        "Bosman €m": st.column_config.NumberColumn(format="€%.1fm"),
        "Hit rate": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f%%")})


def render_leaderboard():
    has_m_exc = "mature_sporting_excess" in clubs.columns and clubs["mature_sporting_excess"].notna().any()
    tw_key = "mature_total_window_score" if (mature_only and "mature_total_window_score" in clubs.columns) else "total_window_score"
    with st.sidebar:
        layout = st.radio("Leaderboard layout", ["Combined", "By league"])
        scale_mode = st.radio(
            "Cross-league scale",
            ["Within-league excess (±vs Lg)", "Raw shrunk (/10)"],
            help="Within-league excess removes league-prior differences for fair cross-league ranking.",
        )
        use_excess = scale_mode.startswith("Within")
        if use_excess:
            axis_map = {
                "Composite Excess (±vs Lg)": ("mature_excess" if mature_only else "rating_excess"),
                "Sporting Excess (±vs Lg)": ("mature_sporting_excess" if (mature_only and has_m_exc) else "sporting_excess"),
                "Financial Excess (±vs Lg)": ("mature_financial_excess" if (mature_only and has_m_exc) else "financial_excess"),
                "Selling Excess (±vs Lg)": "selling_excess",
                "Total Window (75% Buy + 25% Sell)": tw_key,
            }
        else:
            axis_map = {
                "Composite (60/40)": ("mature_rating_shrunk" if mature_only else "rating_shrunk"),
                "Sporting Impact": ("mature_sporting_shrunk" if mature_only else "sporting_shrunk"),
                "Financial ROI": ("mature_financial_shrunk" if mature_only else "financial_shrunk"),
                "Selling Execution": "selling_score_shrunk",
                "Total Window (75% Buy + 25% Sell)": tw_key,
            }
        axis_pick = st.radio("Rank clubs by", list(axis_map))
        sort_col = axis_map[axis_pick]
        min_n = st.slider("Min. signings", 1, 40, 15)
        codes_all = sorted(clubs["leagues"].str.split(", ").explode().unique())
        if layout == "Combined":
            n2c = {LEAGUE_NAME.get(c, c): c for c in codes_all}
            pick = st.selectbox("League", ["All leagues"] + list(n2c))
        else:
            topn = st.slider("Top clubs per league", 5, 25, 10)

    n_filter_col = "mature_n" if mature_only else "n_signings"
    pool = clubs[clubs[n_filter_col].fillna(0) >= min_n].copy()
    pool["League"] = pool["leagues"].map(league_label)

    shrink_note = (
        f"Empirical-Bayes shrinkage (Kish effective-N & season-block bootstrap): "
        f"Composite k≈{results.get('shrinkage_k')}, Sporting k≈{results.get('shrinkage_k_sporting')}, "
        f"Financial k≈{results.get('shrinkage_k_financial')}, "
        f"Selling k≈{rollups.get('outbound_summary', {}).get('shrinkage_k')}."
    )

    if layout == "Combined":
        sub = pool if pick == "All leagues" else \
            pool[pool["leagues"].str.contains(n2c[pick], regex=False)]
        st.subheader("🎯 Club Recruitment Quadrant (Sporting Impact vs. Financial ROI)")
        st.caption(
            "Top-right = **Elite two-way** · Top-left = **Trading factories** · "
            "Bottom-right = **Win-now spenders** · Bottom-left = **Underperforming**."
        )
        qchart = _quadrant_chart(sub, use_excess=use_excess)
        if qchart is not None:
            st.altair_chart(qchart, width="stretch")

        hdr_cols = st.columns([4, 1])
        hdr_cols[0].subheader(f"🏆 Recruitment & selling leaderboard — {axis_pick}")
        hdr_cols[1].download_button(
            "📥 Export clubs CSV", _csv_bytes(sub),
            file_name="club_leaderboard.csv", mime="text/csv",
        )
        st.caption(shrink_note)
        st.altair_chart(_board_chart(sub, sort_col, axis_pick, 25), width="stretch")
        _board_table(sub, sort_col, use_excess=use_excess)
    else:
        st.subheader(f"🏆 Leaderboards by league — {axis_pick}")
        st.caption(shrink_note)
        present = sorted(codes_all, key=lambda c: -(priors.get(c) or 0))
        la = pd.DataFrame([{
            "League": LEAGUE_NAME.get(c, c),
            "Composite": priors.get(c), "Sporting": priors_sport.get(c), "Financial": priors_fin.get(c),
        } for c in present if priors.get(c) is not None])
        lm = la.melt(id_vars="League", value_vars=["Composite", "Sporting", "Financial"],
                     var_name="Axis", value_name="Avg")
        st.markdown("**League averages (ex-ante weighted /10)**")
        st.altair_chart(alt.Chart(lm).mark_bar().encode(
            x=alt.X("League:N", sort=la["League"].tolist(), title=None),
            xOffset="Axis:N",
            y=alt.Y("Avg:Q", title="Avg /10", scale=alt.Scale(domain=[0, 7])),
            color=alt.Color("Axis:N", scale=alt.Scale(
                domain=["Composite", "Sporting", "Financial"],
                range=["#1f77b4", "#2ca02c", "#ff7f0e"])),
            tooltip=["League", "Axis", alt.Tooltip("Avg:Q", format=".2f")]), width="stretch")

        for c in present:
            subc = pool[pool["leagues"].str.contains(c, regex=False)]
            if subc.empty:
                continue
            st.markdown(f"#### {LEAGUE_NAME.get(c, c)}  ·  Composite {priors.get(c, '—')} · "
                        f"Sporting {priors_sport.get(c, '—')} · Financial {priors_fin.get(c, '—')}")
            st.altair_chart(_board_chart(subc, sort_col, axis_pick, topn, color_league=False), width="stretch")
            with st.expander(f"{LEAGUE_NAME.get(c, c)} — full table (within-league Rank CI)"):
                _board_table(subc, sort_col, within_rank=True)

    # Outbound Sales & Bosman Leakage Snapshot
    st.markdown("---")
    st.subheader("💷 Outbound Selling & Asset Retention Across Europe")
    ob_sum = rollups.get("outbound_summary", {})
    st.caption(
        f"**{ob_sum.get('n_sales', 0):,}** disclosed permanent sales totaling **€{ob_sum.get('total_sales_bn', 0)}B** · "
        f"**{ob_sum.get('n_bosman_leaks', 0):,}** prime Bosman leaks (age ≤ 29, MV ≥ €2m) totaling **€{ob_sum.get('total_bosman_leakage_bn', 0)}B**."
    )
    c_sell, c_leak = st.columns(2)
    sell_pool = clubs[(clubs["n_sales"].fillna(0) >= 10) & clubs["selling_score_shrunk"].notna()].copy()
    sell_pool["League"] = sell_pool["leagues"].map(league_label)
    if not sell_pool.empty:
        c_sell.markdown("**Top 15 Selling Clubs (Shrunk Selling Execution /10)**")
        c_sell.altair_chart(alt.Chart(sell_pool.nlargest(15, "selling_score_shrunk")).mark_bar().encode(
            x=alt.X("selling_score_shrunk:Q", title="Selling Execution /10"),
            y=alt.Y("club:N", sort="-x", title=None),
            color=alt.Color("League:N", legend=None),
            tooltip=["club", "League", "n_sales",
                     alt.Tooltip("sales_revenue_m:Q", title="Sales €m", format=".1f"),
                     alt.Tooltip("sale_premium_pct:Q", title="Prem vs MV %", format="+.1f"),
                     alt.Tooltip("academy_sales_m:Q", title="Homegrown/Pre-19 €m", format=".1f"),
                     alt.Tooltip("bosman_leakage_m:Q", title="Bosman €m", format=".1f")]),
            width="stretch")
    if not bdf_active.empty:
        c_leak.markdown("**Top 15 Single-Player Prime Bosman Leaks (MV Lost for €0)**")
        top_lk = bdf_active.nlargest(15, "mv_lost_eur").copy()
        top_lk["mv_m"] = top_lk["mv_lost_eur"] / 1e6
        top_lk["label"] = top_lk["name"] + " (" + top_lk["club"] + " " + top_lk["season_label"] + ")"
        c_leak.altair_chart(alt.Chart(top_lk).mark_bar(color="#c62828").encode(
            x=alt.X("mv_m:Q", title="Forgone MV (€m)"),
            y=alt.Y("label:N", sort="-x", title=None),
            tooltip=["name", "club", "season_label", "age", "to_club",
                     alt.Tooltip("mv_m:Q", title="MV Lost €m", format=".1f")]),
            width="stretch")

    st.markdown("---")
    st.subheader("🧭 Market efficiency by position")
    pos = pd.DataFrame(rollups.get("by_position", []))
    if not pos.empty:
        c1, c2 = st.columns(2)
        c1.markdown("**Fee vs. market value** (negative = paid above TM value)")
        c1.altair_chart(alt.Chart(pos).mark_bar().encode(
            x=alt.X("avg_premium_pct:Q", title="Avg discount vs MV (%)"),
            y=alt.Y("position:N", sort="x", title=None),
            color=alt.condition(alt.datum.avg_premium_pct >= 0, alt.value("#2e7d32"), alt.value("#c62828")),
            tooltip=["position", "n_signings", "avg_premium_pct", "avg_fee_m"]), width="stretch")
        c2.markdown("**Dual-Axis average by position**")
        pm = pos.melt(id_vars=["position", "n_signings", "avg_fee_m"],
                      value_vars=["avg_sporting", "avg_financial"],
                      var_name="Axis", value_name="Score")
        pm["Axis"] = pm["Axis"].map({"avg_sporting": "Sporting", "avg_financial": "Financial"})
        c2.altair_chart(alt.Chart(pm).mark_bar().encode(
            x=alt.X("position:N", sort=list(SLOT_NAMES.values()), title=None),
            xOffset="Axis:N",
            y=alt.Y("Score:Q", title="Avg /10", scale=alt.Scale(domain=[0, 7])),
            color=alt.Color("Axis:N", scale=alt.Scale(
                domain=["Sporting", "Financial"], range=["#2ca02c", "#ff7f0e"])),
            tooltip=["position", "Axis", alt.Tooltip("Score:Q", format=".2f"), "n_signings", "avg_fee_m"]),
            width="stretch")

    st.markdown("---")
    st.subheader("📊 External validity — in-sample & strict (≤y) out-of-time tests")
    vd = pd.DataFrame(val["data"])
    reg = val.get("regression", {})
    reg_s = val.get("regression_sporting", {})
    reg_f = val.get("regression_financial", {})
    oot = val.get("oot", {})
    oot_s = val.get("oot_sporting", {})
    oot_f = val.get("oot_financial", {})
    pl_pre = oot.get("placebo_pre") or {}
    from ftw.validity import backwards_t, interpret as interpret_validity  # lazy: keeps cold start fast
    narr = interpret_validity(val)
    back = backwards_t(val)
    back_num = {n: t for n, t in back.items() if isinstance(t, (int, float))}
    st.info(f"**Takeaway:** {narr['conclusion']}")
    st.caption(
        f"**In-sample (full-spell score, n={val['n']}):** Composite ρ(pos) = **{val['corr_recruitment_vs_position']}**, "
        f"Sporting ρ = **{val.get('corr_sporting_vs_position')}**, Financial ρ = **{val.get('corr_financial_vs_position')}**. "
        "The **strict out-of-time** checks below re-score every signing using **only information available up to season y** (zero y+1 leakage)."
    )
    if reg:
        cols = st.columns(6)
        cols[0].metric("In-sample Pooled β (pos)", f"{reg.get('pooled_beta')} (t={reg.get('pooled_t')})",
                       help="Full-spell score vs league finish controlling for spend + prior pos + league FE, club-clustered SEs.")
        cols[1].metric("In-sample Club FE β", f"{reg.get('fe_beta')} (t={reg.get('fe_t')})",
                       help=f"Within-club fixed effects (Sporting FE t={reg_s.get('fe_t')}, Financial FE t={reg_f.get('fe_t')}).")
        cols[2].metric("Strict ≤y t+1 PPG (vs y-1)", f"t = {oot.get('pre_t1_ppg_t')}",
                       help=f"Zero-leakage score ≤y predicting PPG_(y+1) controlling for pre-window PPG_(y-1) + spend + league FE "
                            f"(β={oot.get('pre_t1_ppg_beta')}, Sport t={oot_s.get('pre_t1_ppg_t')}, Fin t={oot_f.get('pre_t1_ppg_t')}; "
                            f"t+2 t={oot.get('pre_t2_ppg_t')}, t+3 t={oot.get('pre_t3_ppg_t')}).")
        cols[3].metric("Strict ≤y t+1 PPG (above y)", f"t = {oot.get('inc_t1_ppg_t')}",
                       help=f"Incremental check controlling for same-season PPG_y (tests whether year-1 score predicts EXTRA gains in y+1): "
                            f"β={oot.get('inc_t1_ppg_beta')}, Sport t={oot_s.get('inc_t1_ppg_t')}, Fin t={oot_f.get('inc_t1_ppg_t')}.")
        if back_num:
            worst = max(back_num, key=lambda n: abs(back_num[n]))
            short = {"Composite": "Comp", "Sporting": "Sport", "Financial": "Fin"}.get(worst, worst)
            back_lbl = f"{short} t = {back_num[worst]:+.2f}"
        else:
            back_lbl = "—"
        cols[4].metric("Backwards y-1 (largest |t|)", back_lbl,
                       help="Pre-trend check predicting pre-arrival PPG_(y-1) controlling for PPG_(y-2) + spend + league FE: "
                            + ", ".join(f"{n} t={t:+.2f}" if isinstance(t, (int, float)) else f"{n} t=—"
                                        for n, t in back.items())
                            + (f". {narr['backwards_note']}" if narr["backwards_note"] else "."))
        cols[5].metric("Strict ≤y Placebo p", f"p = {pl_pre.get('perm_p_value', '—')}",
                       help=f"100 within-(league, season) shuffles on the zero-leakage ≤y score: "
                            f"mean placebo t = {pl_pre.get('placebo_mean_t')} (sd = {pl_pre.get('placebo_sd_t')}).")
    if narr["backwards_note"]:
        back_ts = ", ".join(
            f"{n} **`t = {t:+.2f}`**" if n in narr["backwards_failing"] else f"{n} `t = {t:+.2f}`"
            for n, t in back_num.items()
        )
        st.caption(
            f"**Backwards check (`PPG_(y-1)` | `PPG_(y-2)`, n={oot.get('back_tm1_ppg_n')}):** "
            f"{back_ts}. {narr['backwards_note']}"
        )
    if not vd.empty:
        vd["League"] = vd["league"].map(LEAGUE_NAME).fillna(vd["league"])
        vplot_mode = st.radio(
            "Validity scatter view",
            [
                "Strict out-of-time: Year-y score (≤y, zero leakage) vs Next-season PPG (t+1)",
                "In-sample: Full-spell Composite vs Same-season League Position",
            ],
            horizontal=True,
        )
        if vplot_mode.startswith("Strict") and "as_of_comp" in vd.columns:
            vsub = vd.dropna(subset=["as_of_comp", "next_ppg"]).copy()
            pts = alt.Chart(vsub).mark_circle(opacity=0.55).encode(
                x=alt.X("as_of_comp:Q", title="Strict ≤y Composite rating /10 (zero future leakage)"),
                y=alt.Y("next_ppg:Q", title="Next-season Points Per Game (PPG t+1)"),
                color=alt.Color("League:N"), size=alt.Size("n_signings:Q", legend=None),
                tooltip=["club", "season", "League",
                         alt.Tooltip("as_of_comp:Q", title="≤y Composite", format=".2f"),
                         alt.Tooltip("next_ppg:Q", title="PPG (t+1)", format=".2f"),
                         alt.Tooltip("prev_ppg:Q", title="Pre-window PPG (t-1)", format=".2f")])
            trend = alt.Chart(vsub).transform_regression("as_of_comp", "next_ppg").mark_line(
                color="#222", strokeDash=[5, 3], size=2
            ).encode(x="as_of_comp:Q", y="next_ppg:Q")
            st.altair_chart(pts + trend, width="stretch")
        else:
            st.altair_chart(alt.Chart(vd).mark_circle(opacity=0.55).encode(
                x=alt.X("recruitment:Q", title="Full-spell Composite recruitment rating /10"),
                y=alt.Y("position:Q", title="League position (1 = top)", scale=alt.Scale(reverse=True)),
                color=alt.Color("League:N"), size=alt.Size("n_signings:Q", legend=None),
                tooltip=["club", "season", "League",
                         alt.Tooltip("recruitment:Q", title="Composite", format=".2f"),
                         alt.Tooltip("sporting:Q", title="Sporting", format=".2f"),
                         alt.Tooltip("financial:Q", title="Financial", format=".2f"),
                         "position", "pos_change"]),
                width="stretch")


# ========================================================= COMPARE CLUBS ====
def render_compare():
    names = clubs.sort_values("club")["club"].tolist()
    pre = [n for n in ["Brighton & Hove Albion", "Manchester United", "Liverpool FC"] if n in names]
    picks = st.sidebar.multiselect("Clubs (2–4)", names, default=pre or names[:2], max_selections=4)
    if len(picks) < 2:
        st.info("Pick at least two clubs in the sidebar to compare.")
        return
    rows = []
    profile_rows = []
    for nm in picks:
        cr = clubs[clubs["club"] == nm].iloc[0]
        cid = cr["club_id"]
        cc = sdf_active[sdf_active["club_id"] == cid]
        spend = cc.loc[cc["fee_eur"].notna(), "fee_eur"].sum()
        recoup = cc.loc[cc["sold"], "sale_fee_eur"].fillna(0).sum()

        comp_v = cr["mature_rating_shrunk"] if mature_only else cr["rating_shrunk"]
        sp_v = cr["mature_sporting_shrunk"] if mature_only else cr["sporting_shrunk"]
        fn_v = cr["mature_financial_shrunk"] if mature_only else cr["financial_shrunk"]
        exc_v = cr["mature_excess"] if mature_only else cr["rating_excess"]
        n_sig = int(cr["mature_n"] or 0) if mature_only else int(cr["n_signings"] or 0)
        tw_v = cr.get("mature_total_window_score") if mature_only else cr.get("total_window_score")
        nv_m = cr.get("mature_net_value_m") if mature_only else cr.get("net_value_m")
        nv = (nv_m * 1e6) if pd.notna(nv_m) else None
        hr = cr.get("mature_hit_rate") if mature_only else cr.get("hit_rate")

        best = cc.loc[cc["rating"].idxmax()] if not cc.empty else None
        rows.append({
            "Club": nm, "League": league_label(cr["leagues"]),
            "±vs Lg": exc_v,
            "Composite": comp_v, "Sporting": sp_v,
            "Financial": fn_v, "Selling": cr.get("selling_score_shrunk"),
            "Total Win": tw_v,
            "Loans /10": cr.get("loan_rating"),
            "Signings": n_sig, "Net spend": fmt_eur(spend - recoup),
            "Net value": fmt_eur(nv, signed=True),
            "Bosman leaks": f"€{cr.get('bosman_leakage_m', 0):.0f}m",
            "Best signing": (f"{best['player']} ({best['rating']})" if best is not None else "—"),
        })
        dims = [
            ("Composite", comp_v),
            ("Sporting", sp_v),
            ("Financial", fn_v),
            ("Selling", cr.get("selling_score_shrunk")),
            ("Loans", cr.get("loan_rating")),
            ("Hit Rate ×10", (hr * 10.0) if pd.notna(hr) else None),
        ]
        for dim, val_d in dims:
            if pd.notna(val_d):
                profile_rows.append({"Club": nm, "Dimension": dim, "Score": round(float(val_d), 2)})

    badge = " · *(Mature ≤23/24 only)*" if mature_only else ""
    st.subheader(f"⚖️ Club head-to-head comparison (Buying + Selling + Loans){badge}")
    st.dataframe(pd.DataFrame(rows).set_index("Club"), width="stretch")

    sub = sdf_active[sdf_active["club_id"].isin(clubs[clubs["club"].isin(picks)]["club_id"])].copy()
    sub["Club"] = sub["club"]

    c_prof, c_map = st.columns(2)
    if profile_rows:
        c_prof.markdown("**6-Dimension Recruitment & Selling Profile (/10)**")
        c_prof.altair_chart(alt.Chart(pd.DataFrame(profile_rows)).mark_bar().encode(
            x=alt.X("Dimension:N", sort=["Composite", "Sporting", "Financial", "Selling", "Loans", "Hit Rate ×10"], title=None),
            xOffset="Club:N",
            y=alt.Y("Score:Q", title="Score /10", scale=alt.Scale(domain=[0, 10])),
            color=alt.Color("Club:N"),
            tooltip=["Club", "Dimension", alt.Tooltip("Score:Q", format=".2f")]),
            width="stretch")

    sub_q = sub.dropna(subset=["sporting", "financial"])
    if not sub_q.empty:
        c_map.markdown("**Head-to-Head 2D Signing Overlay (Sporting vs. Financial)**")
        c_map.altair_chart(alt.Chart(sub_q).mark_circle(opacity=0.72).encode(
            x=alt.X("sporting:Q", title="Sporting Impact /10", scale=alt.Scale(domain=[0, 10])),
            y=alt.Y("financial:Q", title="Financial ROI /10", scale=alt.Scale(domain=[0, 10])),
            color=alt.Color("Club:N"),
            size=alt.Size("fee_m:Q", title="Fee (€m)", scale=alt.Scale(range=[40, 350])),
            tooltip=["Club", "player", "season_label", "group",
                     alt.Tooltip("fee_m:Q", title="Fee €m", format=".1f"),
                     alt.Tooltip("sporting:Q", title="Sporting", format=".2f"),
                     alt.Tooltip("financial:Q", title="Financial", format=".2f"),
                     alt.Tooltip("rating:Q", title="Composite", format=".2f")]),
            width="stretch")

    if not sub.empty:
        grp = (sub.assign(wc=sub["rating"] * sub["weight"], ws=sub["sporting"] * sub["weight"],
                          wf=sub["financial"].fillna(0) * sub["weight"],
                          w_fin=sub["financial"].notna().astype(float) * sub["weight"])
               .groupby(["Club", "group"], as_index=False)
               .agg(wc=("wc", "sum"), ws=("ws", "sum"), wf=("wf", "sum"),
                    weight=("weight", "sum"), w_fin=("w_fin", "sum")))
        grp["Composite"] = grp["wc"] / grp["weight"]
        grp["Sporting"] = grp["ws"] / grp["weight"]
        grp["Financial"] = grp["wf"] / grp["w_fin"].where(grp["w_fin"] > 0)
        grp["position"] = grp["group"].map(SLOT_NAMES)

        a, b = st.columns(2)
        a.markdown("**Sporting Impact by position**")
        a.altair_chart(alt.Chart(grp).mark_bar().encode(
            x=alt.X("position:N", sort=list(SLOT_NAMES.values()), title=None),
            xOffset="Club:N",
            y=alt.Y("Sporting:Q", title="Sporting /10", scale=alt.Scale(domain=[0, 10])),
            color=alt.Color("Club:N"),
            tooltip=["Club", "position", alt.Tooltip("Sporting:Q", format=".2f")]), width="stretch")
        b.markdown("**Financial ROI by position**")
        b.altair_chart(alt.Chart(grp.dropna(subset=["Financial"])).mark_bar().encode(
            x=alt.X("position:N", sort=list(SLOT_NAMES.values()), title=None),
            xOffset="Club:N",
            y=alt.Y("Financial:Q", title="Financial /10", scale=alt.Scale(domain=[0, 10])),
            color=alt.Color("Club:N"),
            tooltip=["Club", "position", alt.Tooltip("Financial:Q", format=".2f")]), width="stretch")

        ps = (sub.assign(wc=sub["rating"] * sub["weight"])
              .groupby(["Club", "season_label"], as_index=False)
              .agg(wc=("wc", "sum"), weight=("weight", "sum")))
        ps["Composite"] = ps["wc"] / ps["weight"]
        st.markdown("**Composite rating by season**")
        st.altair_chart(alt.Chart(ps).mark_line(point=True).encode(
            x=alt.X("season_label:O", title="Season"),
            y=alt.Y("Composite:Q", title="Composite /10", scale=alt.Scale(domain=[0, 10])),
            color=alt.Color("Club:N"),
            tooltip=["Club", "season_label", alt.Tooltip("Composite:Q", format=".2f")]), width="stretch")


if view.startswith("🏟"):
    render_club()
elif view.startswith("🔎"):
    render_explorer()
elif view.startswith("🏆"):
    render_leaderboard()
else:
    render_compare()
