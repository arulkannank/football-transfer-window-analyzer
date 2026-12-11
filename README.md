# Football Transfer-Window Analyzer (2019/20 → 2025/26)

Scrapes **Transfermarkt** (squads, minutes, ages, market values, transfers) and
**SofaScore** (player season ratings) for the top-7 European leagues, detects each
club's problem positions per window, classifies every incoming transfer, scores it
out of 10 across its successive seasons at the club, and aggregates to a grade per
transfer window.

## Quick start

```bash
pip install -r requirements.txt                        # curl_cffi bypasses TLS fingerprinting
python run.py all                                      # scrape everything + score (long!)
# or split the steps:
python run.py collect --leagues GB1 --workers 6        # scrape one league -> data/dataset.pkl
python run.py enrich  --workers 8                      # add all-comp mins, winter dates & injury history
python run.py analyze                                  # score + write data/output/
python run.py sensitivity                              # threshold robustness -> sensitivity.md
python run.py validity                                 # recruitment-vs-results correlation

streamlit run app.py                                   # interactive app (4 views, <0.5s load)

pip install -r requirements-dev.txt && pytest          # 88 unit + integration tests
```

Tests cover parsing, transliteration & team-aware SofaScore matching, statistics
helpers (including season-block cluster bootstrap), the Dual-Axis scoring rubric
(monotonicity, zero minutes coupling in Financial ROI, position-specific
age-depreciation curves, Bosman contract amortization, league-relative fee
floors, date-bounded winter injuries, same-window buy-and-flips, unknown-fee
safeguards, minutes rating shrinkage, prime flop-loan penalties), formation
inference, loan-to-permanent stitching, standalone incoming loans, outbound
sales & Bosman leakage, classification, and end-to-end synthetic runs; they run
in CI on every push.

## Streamlit app (`app.py`)

`streamlit run app.py` opens an interactive app (loading precomputed outputs in
`< 0.5s`, with URL deep-linking `?view=...&club=...` and a global **Mature
windows only (≤2023/24)** sidebar toggle) across four views:

- **🏟️ Club report** — Dual-Axis headline KPIs (**Composite** with **±vs League**
  delta, **Sporting Impact**, **Financial ROI**, **Selling Execution**,
  **Net Value Created**, **Total Window Score**), best/worst signing & window
  cards, auto-generated recruitment & selling report, **2D signing map**,
  signings table with **Cum. WAR**, spell status & **row-click Player Spell
  Timeline drill-down**, windows table, **Outbound Sales & Bosman Leakage** tab,
  **Standalone Loans** tab, squad problems, and by-position breakdowns.
- **🔎 Deal & Window Explorer** — instant cross-league search & filter across
  all permanent signings (by player/club name, league, position, age, fee,
  min seasons, or deal status, with row-click Spell Timeline), a pan-European
  **Best & Worst Windows** leaderboard (`±vs League` or raw shrunk), standalone
  loans finder, and outbound sales / prime Bosman leaks explorer.
- **🏆 League leaderboard** — interactive **2D Club Recruitment Quadrant**
  (**Within-League Excess** or raw shrunk), axis-selectable rankings
  (Composite / Sporting / Financial / Selling / Total Window), Combined or
  By-league layout with **season-block bootstrap rank CIs**, Outbound Selling &
  Prime Bosman Leaks charts, market efficiency by position, and **in-sample +
  strict (`≤ y`, zero-leakage) out-of-time external validity** with scatter toggle.
- **⚖️ Compare clubs** — pick 2–4 clubs for a 6-dimension side-by-side profile
  (Composite, Sporting, Financial, Selling, Loans, Hit Rate), **head-to-head 2D
  signing overlay**, and position/season comparisons.

Needs `data/dataset.pkl` (created by `python run.py collect`; stored in this repo
via **Git LFS**, so install [Git LFS](https://git-lfs.com) and run `git lfs install`
once before cloning — a clone without it gets a small pointer file instead, and the
app and `run.py` will say so and tell you to run `git lfs pull`).

## Deploy on Streamlit Community Cloud

The repo is deploy-ready — `app.py` at the root, `requirements.txt`, and
`data/dataset.pkl` in Git LFS (so no scraping happens in the cloud). The heavy
precomputed exports (`windows.json`, `app_extras.json`) are git-ignored, so a fresh
deploy runs the analysis once on first load (~15 s locally; slower on shared
hosts) and caches it.

1. Go to **https://share.streamlit.io** and sign in with GitHub.
2. **Create app → Deploy a public app from GitHub**.
3. Repository `arulkannank/football-transfer-window-analyzer`, branch `main`,
   main file `app.py`. (Optional: Advanced settings → Python 3.12.)
4. **Deploy.** The first build installs the requirements (a few minutes); the app
   then loads the dataset and runs. You'll get a public `*.streamlit.app` URL.
5. **Check the data arrived.** If the app shows *"dataset.pkl is a Git LFS
   pointer"*, the host didn't download the LFS file: the app has the 133-byte
   pointer rather than the 19 MB dataset.

To refresh the data later: `python run.py collect && python run.py analyze`, then
commit the updated `data/dataset.pkl` and push — Git LFS uploads the new dataset
automatically (`git lfs install` sets up the push hook), and Streamlit redeploys on
push. Each version of the dataset is stored in LFS, and each deploy downloads it,
which both count toward your GitHub LFS storage and bandwidth allowance.

Scope is set in [config.py](config.py): `LEAGUES`, `SEASONS` (2019/20–2025/26),
weights and thresholds. The on-disk HTTP cache (`data/cache/`) makes every run
resumable — only cache misses hit the network.

## Outputs (`data/output/`)

| File | Contents |
|---|---|
| `windows.csv` | one row per club-season-window: buying, outbound sales, problems, resolution, grade |
| `signings.csv` | one row per scored permanent transfer with Cum. WAR, spell status & sub-scores |
| `loans.csv` | one row per standalone incoming loan (Sporting Impact + Loan-Fee Efficiency) |
| `outbound_sales.csv` | per-club outbound sale execution, premium vs MV, academy sales & Bosman leakage |
| `windows.json` | full nested windows + per-season evaluations (for timeline drill-downs) |
| `rollups.json` | overall / by-league / by-club (incl. within-league excess, mature, selling & loans) |
| `summary.md` | pan-European excess leaderboard, top sellers, mature windows, cornerstones & loans |
| `validity.json` | correlations, clustered OLS, club FE, `t+1/t+2/t+3` PPG & permutation placebo test |
| `sensitivity.md` | rank stability across 22 structural & threshold perturbations (global & excess) |

## How it works

### Data sources (all cached)
- League → clubs, league table (per-club matches → minutes denominator).
- Per club-season **performance** page → minutes, age, position.
- Per club-season **kader** page → historical market value per player.
- Per club-season **transfers** page, filtered by window (`w_s=s/w`) → arrivals &
  departures with fee + market value at the time.
- **SofaScore** season statistics → per-player average rating; minutes-weighted
  league averages per position group are derived from matched players.

### Formation-aware problem detection (`ftw/problems.py`, diagnosed on *Y−1*)
Each club's primary formation (`4-3-3`, `4-4-2`, `4-3-1-2`, `3-5-2`, `3-4-2-1`) is
inferred from its prior-season minutes by slot so 3-at-the-back teams (e.g.
Inter, Atalanta, Leverkusen) aren't falsely flagged for lacking wingers. Only
slots required by that formation are **flagged** when fewer than the required
starters reached `STARTER_MINUTES_SHARE` (65%). Three validation layers confirm
severity: below-league-avg rating, YoY group market-value decline (`> 10%`), or
key player age `> 33`.

### Dual-Axis per-transfer scoring (`ftw/scoring.py` & `ftw/baselines.py`)
Every permanent transfer — including **loan-to-permanent** deals stitched across
their combined fee and loan + permanent spell — is scored on **one unified,
strictly monotonic 0–10 scale** across two orthogonal axes (club-level `r ≈ 0.16`):

1. **Sporting Impact (0–10, fee-blind):** per-season blend of **availability**
   (using **all-competitions minutes** vs 75% of all-comp club matches when
   enriched via `run.py enrich`, or 85% of league minutes otherwise; exact
   winter transfer dates when enriched; **50% partial injury relief** floored at
   50% denominator + **fit-weighted multi-season averaging** so a single freak
   ACL year doesn't tank a 5-year iron-man spell while chronically injured flops
   still score low) and within-`(league, season, slot)` **SofaScore z-score**
   quality (`−2σ → 0`, `+1.5σ → 1`).
2. **Pure Financial ROI (0–10, zero minutes coupling):** adjusted for empirical
   **position-specific age-depreciation curves** (`GK/DEF/MID/ATT`), elapsed
   calendar years, **macro MV shocks** (e.g. April 2020 COVID cut),
   **league-relative cost floor** (`35%` of league median fee, €300k–€3.0m, plus
   `55%` MV implicit cost floor for frees), and **contract-amortised Bosman free
   exits**:
   - **Asset return (50%)**: sale fee or residual MV vs. age-expected book cost
     (known fees only; undisclosed fees never double-count MV).
   - **MV trajectory (30%)**: end value vs. age-expected MV from club entry.
   - **Purchase efficiency (20%)**: fee paid vs. Transfermarkt MV at signing
     (±40% span; frees = 0.85).
3. **Composite (0–10):** `60% Sporting + 40% Financial` (`75/25` when purchase
   fee is undisclosed).

### Aggregation, strategy & statistical treatment (`ftw/stats.py`, scipy-free)
- **Ex-ante investment weighting.** Signings are weighted by
  `clip(√(cost ÷ league_median_fee), 0.5, 3.5)`, fixed strictly *before* kick-off
  (no outcome-conditioned weighting or outcome-conditioned dropping of cheap flops).
- **Window Strategy separated from recruitment quality.** Window `Composite`,
  `Sporting`, and `Financial` averages remain pure; formation-aware
  `problem_resolution` (and chronic penalties) enter the separate `window_grade`
  (`75% Composite + 25% Problem Resolution`).
- **Empirical-Bayes shrinkage.** Within-league variance components estimate `k`
  separately for Composite, Sporting, Financial, and Outbound Selling, applied
  using **Kish effective sample size** (`summary.md` reports exact live values
  on every run so docs never drift).
- **Bootstrap intervals.** Season-block cluster bootstrap 95% CIs on club
  Composite ratings plus overall, **within-league-excess**, and within-league
  rank intervals.
- **External validity (`python run.py validity`):** reports **in-sample**
  associations (club-clustered OLS and within-club fixed effects), **strict
  out-of-time** regressions where every signing is re-scored using *only*
  information available up to season `y` (both vs `PPG_(y-1)` and incrementally
  above `PPG_y`), a **backwards pre-trend check** (predicting pre-arrival
  `PPG_(y-1)` controlling for `PPG_(y-2)`), and a within-`(league, season)`
  permutation placebo test. Plain takeaway: the scores measure how well a club's
  signings played and held value once signed, rather than forecasting extra
  future league-table gains beyond current form. Exact figures are auto-generated
  into [`data/output/summary.md`](data/output/summary.md).
- **Sensitivity & structural ablation (`python run.py sensitivity`):** perturbs
  structural weights and calibration spans across global and within-league
  excess rankings (written to [`data/output/sensitivity.md`](data/output/sensitivity.md)).

### Exclusions & matching hygiene
- **Ex-ante exclusions only:** under-18s, own-academy/reserve promotions
  (matched strictly on whole-token reserve markers, suffix-only B-team tokens,
  and rival-disambiguator parity so cross-city and senior clubs like
  `Real Madrid Castilla ↔ Atlético de Madrid`, `Atlético Madrid B ↔ Real Madrid`,
  `Barcelona ↔ RCD Espanyol Barcelona`, or `Fortuna Köln ↔ 1.FC Köln` never
  collide), undocumented ghost rows with neither fee nor MV+selling club, and unknown-fee re-registrations of prior senior roster
  players. Standalone incoming loans are evaluated on their own dedicated track
  (`loans.csv`). Cheap flops and 0-minute signings are **retained** at their low
  ex-ante weight (`0.5`).
- **SofaScore matching (`ftw/sofa.py`):** transliterates non-NFKD characters
  (`ł, đ, ø, ß, æ, œ, ı`) and uses single-team club resolution + team-scoped
  matching (`99.4%` player-season match rate, `99.6%` minutes-weighted).
- **Releases (`Without Club` / `Retired`)** end the player's spell cleanly with
  €0 realized end value (for both paid and free signings) without being counted
  as market sales.
