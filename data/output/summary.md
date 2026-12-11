# Transfer-window analysis 2019/20–2025/26 (Dual-Axis + Outbound + Loans)

- Windows analysed (with signings): **1562**
- Permanent signings scored: **7408** (incl. **542** loan-to-permanent stitched deals)
- Standalone incoming loans scored: **2230** (avg loan rating **5.019/10**)
- Outbound market sales: **3604** (**€36.39B** total) · Prime Bosman leaks (age ≤ 29, MV ≥ €2m): **538** (**€3.96B** forgone MV)
- Overall weighted means: Composite **4.544/10** · Sporting **4.364/10** · Financial **4.853/10** (Mature ≤23/24 Composite: **4.427/10**)
- Empirical-Bayes shrinkage k ≈ **44.8** (Sporting k≈40.3, Financial k≈22.0; Kish effective-N & season-block bootstrap).
- **In-sample validity** (`n=930` club-seasons, full-spell score): Spearman ρ(Composite, pos) = **-0.273**, controlled Pooled OLS β = **-0.633 (t=-5.19)**, Within-club FE β = **-0.271 (t=-2.36)**.
- **Strict out-of-time validity** (zero future leakage — scored strictly using info ≤ season `y`): vs pre-window `PPG_(y-1)` baseline: `t+1` PPG β = **0.0315 (t=2.8, placebo p=0.02)**, `t+2` t = **2.51**, `t+3` t = **3.09** · incremental above same-season `PPG_y`: `t+1` PPG β = **-0.0069 (t=-0.61)**, `t+2` t = **-0.85**, `t+3` t = **0.66**.
- **Backwards pre-trend check** (predicting pre-arrival `PPG_(y-1)` from `≤ y` scores, controlling for `PPG_(y-2)` + spend + league FE, `n=713`): Composite `t = -0.37`, Sporting `t = -1.47`, Financial **`t = +2.34`**. The Financial score "predicts" the season before the signings arrived (t = +2.34), so part of its signal likely reflects the club's form before the window rather than recruitment alone. Composite and Sporting pass.
- **Takeaway:** These scores measure how well a club's signings played and held value once signed. Higher-scoring clubs do finish better the following season (t = +2.80 against the pre-window baseline), but no better than their current-season results already imply (t = -0.61).

## League averages (ex-ante weighted /10)
| League | Signings | Composite | Sporting | Financial |
|---|---:|---:|---:|---:|
| Eredivisie | 1033 | 4.781 | 4.546 | 5.173 |
| Ligue 1 | 1016 | 4.71 | 4.653 | 4.829 |
| Bundesliga | 860 | 4.696 | 4.458 | 5.066 |
| LaLiga | 913 | 4.607 | 4.375 | 5.012 |
| Liga Portugal | 1306 | 4.555 | 4.291 | 5.049 |
| Premier League | 974 | 4.379 | 4.377 | 4.401 |
| Serie A | 1306 | 4.226 | 4.021 | 4.552 |

## Top 20 clubs across Europe (≥15 signings, ranked by Within-League Excess ±vs League)
| Club | League | N | ±vs Lg | Composite | Sporting | Financial | Selling | Total Win | Net Value |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Bologna FC 1909 | Serie A | 62 | +0.402 | 4.628 | 4.288 | 5.362 | 4.811 | 4.674 | €+179.9m |
| Real Betis Balompié | LaLiga | 50 | +0.364 | 4.971 | 4.652 | 5.676 | 4.135 | 4.762 | €+112.2m |
| FC Twente Enschede | Eredivisie | 45 | +0.353 | 5.134 | 4.753 | 5.98 | 4.321 | 4.931 | €+72.5m |
| Fulham FC | Premier League | 29 | +0.322 | 4.701 | 4.65 | 5.021 | 4.91 | 4.753 | €+24.1m |
| SC Heerenveen | Eredivisie | 58 | +0.316 | 5.097 | 5.001 | 5.24 | 4.392 | 4.921 | €+61.0m |
| Sunderland AFC | Premier League | 16 | +0.311 | 4.69 | 4.666 | 5.006 | 5.217 | 4.822 | €+49.0m |
| Borussia Dortmund | Bundesliga | 35 | +0.302 | 4.998 | 5.036 | 4.972 | 3.816 | 4.702 | €+37.5m |
| PSV Eindhoven | Eredivisie | 44 | +0.299 | 5.08 | 4.992 | 5.3 | 4.035 | 4.819 | €+137.0m |
| Arsenal FC | Premier League | 39 | +0.298 | 4.677 | 4.884 | 4.43 | 3.915 | 4.486 | €-132.0m |
| Sporting CP | Liga Portugal | 51 | +0.285 | 4.84 | 4.731 | 5.102 | 5.166 | 4.921 | €+181.5m |
| FC Porto | Liga Portugal | 50 | +0.278 | 4.833 | 4.664 | 5.222 | 4.638 | 4.784 | €+194.1m |
| AC Milan | Serie A | 58 | +0.271 | 4.497 | 4.424 | 4.676 | 4.229 | 4.43 | €+0.5m |
| Bayern Munich | Bundesliga | 37 | +0.260 | 4.956 | 4.836 | 5.242 | 4.149 | 4.754 | €+72.0m |
| FC Utrecht | Eredivisie | 60 | +0.248 | 5.029 | 4.601 | 5.963 | 4.758 | 4.961 | €+85.1m |
| VfB Stuttgart | Bundesliga | 44 | +0.241 | 4.937 | 4.53 | 5.731 | 4.483 | 4.824 | €+386.0m |
| Olympique Marseille | Ligue 1 | 63 | +0.239 | 4.949 | 4.944 | 4.966 | 4.068 | 4.729 | €+52.5m |
| Liverpool FC | Premier League | 25 | +0.237 | 4.616 | 4.609 | 4.805 | 5.065 | 4.728 | €+48.7m |
| Girona FC | LaLiga | 29 | +0.235 | 4.842 | 4.645 | 5.312 | 4.428 | 4.739 | €+68.3m |
| RC Lens | Ligue 1 | 61 | +0.234 | 4.944 | 4.663 | 5.598 | 4.878 | 4.928 | €+281.3m |
| Manchester City | Premier League | 44 | +0.209 | 4.588 | 4.667 | 4.544 | 4.933 | 4.674 | €+3.5m |

## Top 15 selling clubs (≥10 sales, Outbound Sales Execution & Retention)
*Homegrown / Pre-19 Sales includes confirmed academy promotions plus players aged ≤ 23 with no paid arrival since 2019/20.*
| Club | League | Sales | Revenue | Prem vs MV | Homegrown/Pre-19 | Bosman Leaks | Selling /10 |
|---|---|---:|---:|---:|---:|---:|---:|
| Casa Pia AC | Liga Portugal | 13 | €29.0m | +136.5% | €12.2m | €4.0m | 5.941 |
| FC Famalicão | Liga Portugal | 16 | €115.3m | +65.1% | €21.6m | €8.0m | 5.675 |
| Genoa CFC | Serie A | 37 | €286.4m | +45.8% | €111.5m | €3.0m | 5.595 |
| CF Estrela Amadora | Liga Portugal | 12 | €20.4m | +68.4% | €8.8m | €0.0m | 5.584 |
| Parma Calcio 1913 | Serie A | 25 | €118.5m | +39.1% | €34.3m | €2.5m | 5.476 |
| GD Estoril Praia | Liga Portugal | 15 | €33.9m | +30.0% | €18.6m | €2.0m | 5.459 |
| Aston Villa | Premier League | 25 | €525.6m | +28.1% | €147.7m | €28.7m | 5.447 |
| AS Saint-Étienne | Ligue 1 | 11 | €105.0m | +103.9% | €90.8m | €4.4m | 5.447 |
| Portimonense SAD | Liga Portugal | 13 | €36.7m | +42.8% | €5.0m | €0.0m | 5.438 |
| Nottingham Forest | Premier League | 21 | €288.7m | +29.0% | €58.6m | €17.0m | 5.322 |
| Newcastle United | Premier League | 13 | €349.3m | +26.7% | €42.0m | €12.0m | 5.266 |
| Wolverhampton Wanderers | Premier League | 36 | €705.2m | +18.2% | €101.3m | €22.0m | 5.263 |
| FC Empoli | Serie A | 27 | €134.6m | +9.2% | €84.5m | €2.5m | 5.252 |
| Atalanta BC | Serie A | 63 | €786.3m | +12.5% | €211.6m | €0.0m | 5.231 |
| Leicester City | Premier League | 10 | €273.9m | +39.4% | €97.5m | €14.0m | 5.216 |

## Best 20 mature windows (≤23/24, ≥3 signings, ranked by ±vs League)
| League | Club | Season | Window | Form. | N | Composite | Sporting | Financial | Strategy |
|---|---|---|---|---|---:|---:|---:|---:|---:|
| Serie A | Bologna FC 1909 | 22/23 | summer | 4-3-3 | 8 | 6.274 | 5.285 | 7.757 | 10.0 |
| Serie A | Bologna FC 1909 | 19/20 | summer | 4-3-3 | 12 | 5.428 | 5.43 | 5.427 | 10.0 |
| Serie A | Bologna FC 1909 | 23/24 | summer | 4-3-3 | 8 | 5.695 | 5.315 | 6.264 | 5.0 |
| Liga Portugal | Sporting CP | 23/24 | summer | 4-3-3 | 4 | 7.701 | 8.252 | 6.876 | 10.0 |
| LaLiga | Real Betis Balompié | 23/24 | summer | 4-3-3 | 8 | 6.067 | 5.336 | 7.195 | 6.0 |
| Eredivisie | SC Heerenveen | 19/20 | summer | 4-3-3 | 4 | 7.388 | 8.086 | 6.113 | 10.0 |
| Liga Portugal | Rio Ave FC | 19/20 | summer | 4-3-3 | 5 | 7.781 | 7.602 | 8.151 | 7.5 |
| LaLiga | Girona FC | 23/24 | summer | 4-3-3 | 7 | 6.806 | 6.178 | 7.748 | 10.0 |
| Serie A | SSC Napoli | 22/23 | summer | 4-3-3 | 6 | 7.039 | 7.236 | 6.744 | 0.0 |
| Eredivisie | FC Twente Enschede | 22/23 | summer | 4-3-3 | 6 | 6.06 | 5.717 | 6.676 | 10.0 |
| LaLiga | Real Betis Balompié | 21/22 | summer | 4-3-3 | 4 | 6.081 | 5.958 | 6.266 | 1.0 |
| Eredivisie | FC Twente Enschede | 21/22 | summer | 4-3-3 | 8 | 5.78 | 5.373 | 6.456 | 10.0 |
| Eredivisie | PSV Eindhoven | 23/24 | summer | 4-3-3 | 4 | 6.872 | 6.384 | 7.605 | 6.67 |
| Premier League | Arsenal FC | 23/24 | summer | 4-3-3 | 3 | 7.088 | 8.478 | 5.004 | 10.0 |
| Eredivisie | SC Heerenveen | 21/22 | winter | 4-3-3 | 4 | 6.733 | 7.055 | 6.242 | 5.17 |
| Bundesliga | Borussia Dortmund | 23/24 | summer | 3-5-2 | 4 | 6.687 | 7.051 | 6.141 | 10.0 |
| Premier League | Fulham FC | 23/24 | summer | 4-3-3 | 6 | 5.752 | 5.61 | 5.965 | 10.0 |
| Premier League | Fulham FC | 22/23 | summer | - | 7 | 5.621 | 5.509 | 5.788 | 10.0 |
| Eredivisie | PSV Eindhoven | 22/23 | summer | 4-3-3 | 6 | 6.433 | 7.056 | 5.498 | 10.0 |
| Ligue 1 | RC Lens | 20/21 | summer | - | 6 | 6.885 | 6.394 | 7.623 | 10.0 |

## Worst 20 windows (≥3 signings, ranked by ±vs League)
| League | Club | Season | Window | Form. | N | Composite | Sporting | Financial | Unaddressed |
|---|---|---|---|---|---:|---:|---:|---:|---|
| Liga Portugal | CD Santa Clara | 25/26 | summer | 4-3-3 | 9 | 2.458 | 2.176 | 4.535 | MID |
| Eredivisie | RKC Waalwijk | 19/20 | summer | - | 6 | 1.682 | 1.261 | 2.302 | - |
| Liga Portugal | GD Chaves | 22/23 | summer | - | 13 | 2.931 | 2.676 | 3.291 | - |
| LaLiga | Cádiz CF | 20/21 | summer | - | 12 | 2.58 | 2.215 | 3.126 | - |
| Serie A | Parma Calcio 1913 | 19/20 | summer | 4-3-3 | 13 | 2.144 | 0.776 | 4.47 | LB |
| Liga Portugal | CD Santa Clara | 22/23 | summer | 4-3-3 | 13 | 3.426 | 2.628 | 4.623 | RW |
| Liga Portugal | CD Santa Clara | 21/22 | summer | 4-3-3 | 7 | 3.158 | 2.493 | 4.156 | MID |
| Serie A | Genoa CFC | 19/20 | summer | 3-5-2 | 12 | 1.974 | 1.772 | 2.295 | - |
| Eredivisie | RKC Waalwijk | 22/23 | summer | 3-4-2-1 | 7 | 3.154 | 3.39 | 2.799 | CB |
| Liga Portugal | CD Santa Clara | 20/21 | summer | 4-3-3 | 8 | 3.74 | 3.144 | 4.516 | RB |
| Liga Portugal | GD Chaves | 23/24 | summer | 4-3-3 | 13 | 3.357 | 3.146 | 3.651 | - |
| Liga Portugal | CD Santa Clara | 25/26 | winter | 4-3-3 | 5 | 3.724 | 2.376 | 5.905 | - |
| Liga Portugal | CD Santa Clara | 22/23 | winter | 4-3-3 | 4 | 4.117 | 3.506 | 4.909 | RW |
| Liga Portugal | Portimonense SAD | 20/21 | winter | 4-3-3 | 4 | 2.427 | 2.357 | 2.622 | - |
| Liga Portugal | CD Santa Clara | 24/25 | summer | - | 8 | 4.059 | 3.224 | 6.251 | - |
| Eredivisie | Fortuna Sittard | 21/22 | summer | 4-3-3 | 8 | 2.927 | 2.565 | 3.469 | LW |
| Eredivisie | RKC Waalwijk | 23/24 | summer | 3-4-2-1 | 9 | 3.783 | 3.309 | 4.622 | - |
| Eredivisie | Excelsior Rotterdam | 22/23 | summer | - | 9 | 2.683 | 1.963 | 3.984 | - |
| Bundesliga | FC Schalke 04 | 22/23 | summer | - | 14 | 3.474 | 2.836 | 4.448 | - |
| Eredivisie | Fortuna Sittard | 19/20 | summer | 4-3-3 | 8 | 3.024 | 2.962 | 2.984 | RB |

## Best 25 multi-season signings (≥2 seasons, Composite)
| Player | Club | Season | Fee | Sold | Sale | Cum.WAR | Composite | Sporting | Financial |
|---|---|---|---:|:--:|---:|---:|---:|---:|---:|
| Nico Paz | Como 1907 | 24/25 | €6.0m | N |  | 2.00 | 10.0 | 10.0 | 10.0 |
| Bart van Rooij | FC Twente Enschede | 24/25 | €900k | N |  | 1.91 | 9.732 | 9.553 | 10.0 |
| Oumar Solet | Udinese Calcio | 24/25 |  | N |  | 1.50 | 9.688 | 10.0 | 8.75 |
| Nadiem Amiri | 1.FSV Mainz 05 | 23/24 | €1.0m | N |  | 2.29 | 9.655 | 9.425 | 10.0 |
| Michael Olise | Bayern Munich | 24/25 | €53.0m | N |  | 2.00 | 9.615 | 10.0 | 9.038 |
| Jonathan Clauss | RC Lens | 20/21 | €0 | Y | €7.5m | 1.91 | 9.599 | 9.532 | 9.7 |
| Ibrahim Sangaré | PSV Eindhoven | 20/21 | €7.0m | Y | €35.0m | 2.86 | 9.591 | 9.547 | 9.658 |
| Maximilian Mittelstädt | VfB Stuttgart | 23/24 | €500k | N |  | 2.79 | 9.591 | 9.318 | 10.0 |
| Joey Veerman | PSV Eindhoven | 21/22 | €6.0m | N |  | 4.40 | 9.575 | 9.72 | 9.357 |
| Erling Haaland | Manchester City | 22/23 | €60.0m | N |  | 4.00 | 9.566 | 10.0 | 8.915 |
| Tobias Lauritsen | Sparta Rotterdam | 22/23 | €450k | N |  | 3.90 | 9.566 | 9.777 | 9.25 |
| Souffian El Karouani | FC Utrecht | 23/24 | €0 | N |  | 2.79 | 9.47 | 9.317 | 9.7 |
| Omar Marmoush | Eintracht Frankfurt | 23/24 | €0 | Y | €75.0m | 1.43 | 9.455 | 9.291 | 9.7 |
| Zian Flemming | Fortuna Sittard | 20/21 | €200k | Y | €2.5m | 1.82 | 9.441 | 9.068 | 10.0 |
| Filip Kostić | Eintracht Frankfurt | 19/20 | €6.3m | Y | €14.7m | 2.90 | 9.437 | 9.685 | 9.066 |
| Nico Schlotterbeck | Borussia Dortmund | 22/23 | €20.0m | N |  | 3.87 | 9.425 | 9.752 | 8.934 |
| Giovanni Di Lorenzo | SSC Napoli | 19/20 | €9.8m | N |  | 6.85 | 9.407 | 9.826 | 8.778 |
| Sergio Peña | FC Emmen | 19/20 | €0 | N |  | 1.88 | 9.371 | 9.418 | 9.3 |
| Romain Faivre | Stade Brestois 29 | 20/21 | €400k | Y | €15.0m | 1.54 | 9.366 | 9.424 | 9.278 |
| Nick Olij | Sparta Rotterdam | 22/23 |  | Y | €3.0m | 2.87 | 9.351 | 9.551 | 8.75 |
| Khvicha Kvaratskhelia | SSC Napoli | 22/23 | €13.3m | Y | €80.0m | 2.45 | 9.345 | 9.386 | 9.283 |
| Vangelis Pavlidis | Willem II Tilburg | 19/20 | €250k | Y | €2.5m | 1.77 | 9.321 | 8.869 | 10.0 |
| Philippe Rommens | Go Ahead Eagles | 21/22 | €0 | Y | €1.5m | 2.73 | 9.308 | 9.046 | 9.7 |
| Angelo Stiller | VfB Stuttgart | 23/24 | €5.5m | N |  | 2.88 | 9.259 | 9.598 | 8.75 |
| Marcus Thuram | Inter Milan | 23/24 | €0 | N |  | 2.76 | 9.258 | 9.209 | 9.331 |

## Top 20 cumulative-impact cornerstones (WAR-seasons)
*ranked by elite-starter season equivalents delivered at the club*
| Player | Club | Season | Fee | Sold | Sale | Cum.WAR | Composite | Sporting | Financial |
|---|---|---|---:|:--:|---:|---:|---:|---:|---:|
| Giovanni Di Lorenzo | SSC Napoli | 19/20 | €9.8m | N |  | 6.85 | 9.407 | 9.826 | 8.778 |
| Bruno Fernandes | Manchester United | 19/20 | €65.0m | N |  | 6.34 | 9.12 | 9.918 | 7.922 |
| Nicolò Barella | Inter Milan | 20/21 | €44.5m | N |  | 6.33 | 8.565 | 9.077 | 7.798 |
| Vincenzo Grifo | SC Freiburg | 19/20 | €7.0m | N |  | 6.08 | 9.026 | 8.673 | 9.556 |
| Benjamin André | LOSC Lille | 19/20 | €7.0m | N |  | 6.04 | 9.074 | 8.623 | 9.75 |
| Frenkie de Jong | FC Barcelona | 19/20 | €86.0m | N |  | 6.02 | 6.741 | 8.393 | 4.264 |
| Nicolás Otamendi | SL Benfica | 20/21 | €15.0m | N |  | 5.88 | 6.962 | 9.803 | 2.701 |
| Marcos Llorente | Atlético de Madrid | 19/20 | €30.0m | N |  | 5.79 | 7.897 | 8.242 | 7.379 |
| Gianluca Mancini | AS Roma | 20/21 | €26.0m | N |  | 5.79 | 7.203 | 8.264 | 5.611 |
| Theo Hernández | AC Milan | 19/20 | €22.8m | Y | €25.0m | 5.73 | 7.809 | 9.555 | 5.191 |
| Téji Savanier | Montpellier HSC | 19/20 | €9.5m | N |  | 5.66 | 8.535 | 9.441 | 7.176 |
| Rodri | Manchester City | 19/20 | €70.0m | N |  | 5.66 | 8.526 | 9.012 | 7.797 |
| Bryan Cristante | AS Roma | 19/20 | €30.6m | N |  | 5.53 | 6.146 | 8.034 | 3.315 |
| Julian Brandt | Borussia Dortmund | 19/20 | €25.0m | N |  | 5.52 | 7.086 | 7.812 | 5.997 |
| Edmond Tapsoba | Bayer 04 Leverkusen | 19/20 | €20.2m | N |  | 5.37 | 7.601 | 8.212 | 6.684 |
| Pedro Gonçalves | Sporting CP | 20/21 | €13.5m | N |  | 5.32 | 8.712 | 9.324 | 7.794 |
| Álex Remiro | Real Sociedad | 19/20 | €0 | N |  | 5.31 | 8.433 | 7.589 | 9.7 |
| Rafael Leão | AC Milan | 19/20 | €49.5m | N |  | 5.31 | 7.138 | 7.607 | 6.434 |
| Gabriel | Arsenal FC | 20/21 | €26.0m | N |  | 5.28 | 8.549 | 8.749 | 8.25 |
| Rúben Dias | Manchester City | 20/21 | €71.6m | N |  | 5.22 | 7.456 | 8.754 | 5.508 |

## Best 20 trades (bought, then sold)
*disclosed sale fee > €0, ranked by Dual-Axis Composite*
| Player | Club | Season | Fee | Sold | Sale | Cum.WAR | Composite | Sporting | Financial |
|---|---|---|---:|:--:|---:|---:|---:|---:|---:|
| David Raum | TSG 1899 Hoffenheim | 21/22 | €0 | Y | €26.0m | 1.00 | 9.88 | 10.0 | 9.7 |
| André Ferreira | FC Paços de Ferreira | 21/22 |  | Y | €750k | 1.00 | 9.688 | 10.0 | 8.75 |
| Mehdi Taremi | Rio Ave FC | 19/20 | €0 | Y | €4.7m | 0.96 | 9.636 | 9.593 | 9.7 |
| Jonathan Clauss | RC Lens | 20/21 | €0 | Y | €7.5m | 1.91 | 9.599 | 9.532 | 9.7 |
| Ibrahim Sangaré | PSV Eindhoven | 20/21 | €7.0m | Y | €35.0m | 2.86 | 9.591 | 9.547 | 9.658 |
| Konstantinos Mavropanos | VfB Stuttgart | 22/23 | €3.2m | Y | €20.0m | 1.00 | 9.566 | 10.0 | 8.915 |
| Omar Marmoush | Eintracht Frankfurt | 23/24 | €0 | Y | €75.0m | 1.43 | 9.455 | 9.291 | 9.7 |
| Zian Flemming | Fortuna Sittard | 20/21 | €200k | Y | €2.5m | 1.82 | 9.441 | 9.068 | 10.0 |
| Filip Kostić | Eintracht Frankfurt | 19/20 | €6.3m | Y | €14.7m | 2.90 | 9.437 | 9.685 | 9.066 |
| Romain Faivre | Stade Brestois 29 | 20/21 | €400k | Y | €15.0m | 1.54 | 9.366 | 9.424 | 9.278 |
| Nick Olij | Sparta Rotterdam | 22/23 |  | Y | €3.0m | 2.87 | 9.351 | 9.551 | 8.75 |
| Khvicha Kvaratskhelia | SSC Napoli | 22/23 | €13.3m | Y | €80.0m | 2.45 | 9.345 | 9.386 | 9.283 |
| Vangelis Pavlidis | Willem II Tilburg | 19/20 | €250k | Y | €2.5m | 1.77 | 9.321 | 8.869 | 10.0 |
| Fredrik Aursnes | Feyenoord Rotterdam | 21/22 | €750k | Y | €13.0m | 0.89 | 9.309 | 8.848 | 10.0 |
| Philippe Rommens | Go Ahead Eagles | 21/22 | €0 | Y | €1.5m | 2.73 | 9.308 | 9.046 | 9.7 |
| Pierre-Emerick Aubameyang | Olympique Marseille | 23/24 | €0 | Y | €9.0m | 0.90 | 9.256 | 8.96 | 9.7 |
| Marc Cucurella | Brighton & Hove Albion | 21/22 | €18.0m | Y | €65.3m | 0.92 | 9.243 | 9.239 | 9.25 |
| Robin Pröpper | FC Twente Enschede | 21/22 | €0 | Y | €3.2m | 2.66 | 9.201 | 8.869 | 9.7 |
| Viktor Gyökeres | Sporting CP | 23/24 | €24.0m | Y | €66.9m | 2.00 | 9.2 | 10.0 | 8.0 |
| Joey Veerman | SC Heerenveen | 19/20 | €550k | Y | €6.0m | 2.46 | 9.198 | 9.997 | 8.0 |

## Worst 20 big-money signings (fee ≥ €25m)
| Player | Club | Season | Fee | Sold | Sale | Cum.WAR | Composite | Sporting | Financial |
|---|---|---|---:|:--:|---:|---:|---:|---:|---:|
| Reinier | Real Madrid | 19/20 | €30.0m | Y | €0 | 0.00 | 0.2 | 0.0 | 0.5 |
| Wesley Moraes | Aston Villa | 19/20 | €25.0m | Y | €0 | 0.70 | 0.617 | 0.779 | 0.375 |
| Jean-Philippe Gbamin | Everton FC | 19/20 | €25.0m | N |  | 0.15 | 0.702 | 0.325 | 1.268 |
| Stefano Sensi | Inter Milan | 20/21 | €27.2m | Y | €0 | 0.72 | 0.765 | 1.209 | 0.1 |
| Arnaud Kalimuendo | Nottingham Forest | 25/26 | €30.0m | N |  | 0.10 | 0.772 | 0.983 | 0.455 |
| Kalvin Phillips | Manchester City | 22/23 | €49.0m | N |  | 0.22 | 0.789 | 0.615 | 1.05 |
| Jeff Reine-Adélaïde | Olympique Lyon | 19/20 | €25.0m | Y | €0 | 0.55 | 0.829 | 1.381 | 0.0 |
| Rony Lopes | Sevilla FC | 19/20 | €25.0m | Y | €0 | 0.15 | 0.917 | 0.62 | 1.363 |
| Lorenzo Lucca | SSC Napoli | 25/26 | €35.0m | N |  | 0.16 | 0.958 | 1.596 | 0.0 |
| Neto | FC Barcelona | 19/20 | €26.0m | Y | €0 | 0.53 | 1.057 | 1.761 | 0.0 |
| Nicolò Rovella | Juventus FC | 20/21 | €26.0m | Y | €17.0m | 0.01 | 1.073 | 0.108 | 2.52 |
| Arthur Melo | Juventus FC | 20/21 | €80.6m | N |  | 0.83 | 1.094 | 1.824 | 0.0 |
| Nikola Vlašić | West Ham United | 21/22 | €30.0m | Y | €10.6m | 0.23 | 1.109 | 1.181 | 1.0 |
| Miralem Pjanić | FC Barcelona | 20/21 | €60.0m | Y | €0 | 0.31 | 1.147 | 1.801 | 0.167 |
| Roméo Lavia | Chelsea FC | 23/24 | €62.1m | N |  | 0.48 | 1.172 | 1.818 | 0.202 |
| Cristian Romero | Juventus FC | 19/20 | €31.5m | Y | €17.0m | 0.00 | 1.172 | 0.0 | 2.931 |
| Luka Jović | Real Madrid | 19/20 | €63.0m | Y | €0 | 0.42 | 1.204 | 1.424 | 0.875 |
| Joaquín Correa | Inter Milan | 22/23 | €33.3m | Y | €0 | 0.84 | 1.22 | 2.033 | 0.0 |
| Bryan Gil | Tottenham Hotspur | 21/22 | €25.0m | Y | €6.0m | 0.38 | 1.302 | 1.226 | 1.417 |
| Donny van de Beek | Manchester United | 20/21 | €39.0m | Y | €500k | 0.52 | 1.303 | 1.315 | 1.284 |

## Best 15 standalone incoming loans
| Player | Club | Season | Window | Loan Fee | MV | Sporting | Loan Eff | Rating |
|---|---|---|---|---:|---:|---:|---:|---:|
| Eric García | Girona FC | 23/24 | summer | €0 | €10.0m | 10.0 | 9.0 | 9.8 |
| João Cancelo | FC Barcelona | 23/24 | summer | €0 | €50.0m | 10.0 | 9.0 | 9.8 |
| Hervé Koffi | Angers SCO | 25/26 | summer | €0 | €1.2m | 10.0 | 9.0 | 9.8 |
| Fábio Martins | FC Famalicão | 19/20 | summer | €0 | €1.5m | 10.0 | 9.0 | 9.8 |
| Pedro Porro | Sporting CP | 20/21 | summer | €0 | €9.0m | 10.0 | 9.0 | 9.8 |
| Jacob Rasmussen | Vitesse Arnhem | 20/21 | summer | €0 | €2.8m | 9.994 | 9.0 | 9.795 |
| Sebastiano Esposito | Cagliari Calcio | 25/26 | summer | €0 | €8.5m | 9.972 | 9.0 | 9.778 |
| Sven Botman | SC Heerenveen | 19/20 | summer | €0 | €300k | 9.818 | 9.0 | 9.654 |
| Joël Drommel | Sparta Rotterdam | 25/26 | summer | €0 | €1.5m | 9.797 | 9.0 | 9.638 |
| Dies Janse | FC Groningen | 25/26 | summer | €0 | €900k | 9.778 | 9.0 | 9.622 |
| Djordje Petrovic | RC Strasbourg Alsace | 24/25 | summer | €0 | €20.0m | 9.73 | 9.0 | 9.584 |
| Bruno Costa | FC Paços de Ferreira | 20/21 | summer | €0 | €1.6m | 9.673 | 9.0 | 9.538 |
| Mio Backhaus | FC Volendam | 23/24 | summer | €0 | €300k | 9.661 | 9.0 | 9.529 |
| Savinho | Girona FC | 23/24 | summer | €0 | €5.0m | 9.659 | 9.0 | 9.527 |
| João Palhinha | Sporting CP | 20/21 | summer | €0 | €4.8m | 9.605 | 9.0 | 9.484 |
