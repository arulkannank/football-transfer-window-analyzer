# Sensitivity & Structural Ablation Analysis

Baseline overall composite mean: **4.544/10**. Each structural weight and calibration parameter is perturbed down and up to verify rank stability on both global shrunk scores and within-league excess skill.

| Parameter | Tested | Spearman ρ (global) | Spearman ρ (excess) | Top-20 excess kept | Mean Δ |
|---|---|---:|---:|---:|---:|
| Composite Sporting weight | 0.6→0.45 | 0.975 | 0.969 | 16/20 | +0.062 |
| Composite Sporting weight | 0.6→0.75 | 0.974 | 0.972 | 16/20 | -0.062 |
| Sporting availability weight | 0.45→0.3 | 0.995 | 0.996 | 19/20 | -0.179 |
| Sporting availability weight | 0.45→0.6 | 0.996 | 0.995 | 19/20 | +0.179 |
| All-comp full-availability bar | 0.75→0.65 | 0.997 | 0.997 | 19/20 | +0.2 |
| All-comp full-availability bar | 0.75→0.85 | 0.998 | 0.998 | 19/20 | -0.205 |
| Injury relief fraction | 0.5→0.0 | 0.988 | 0.993 | 18/20 | -0.123 |
| Injury relief fraction | 0.5→0.75 | 0.998 | 0.999 | 20/20 | +0.049 |
| Bosman amortization credit | 0.8→0.0 | 0.99 | 0.989 | 19/20 | -0.086 |
| Bosman amortization credit | 0.8→0.5 | 0.999 | 0.998 | 20/20 | -0.033 |
| Rating minutes shrinkage | 450.0→0.0 | 0.997 | 0.997 | 20/20 | -0.048 |
| Rating minutes shrinkage | 450.0→900.0 | 0.999 | 0.999 | 19/20 | +0.013 |
| Flop-loan season weight | 0.5→0.0 | 0.994 | 0.995 | 19/20 | +0.041 |
| Flop-loan season weight | 0.5→1.0 | 0.999 | 0.998 | 19/20 | -0.021 |
| Quality z-score span | 3.5→2.5 | 0.998 | 0.997 | 18/20 | +0.346 |
| Quality z-score span | 3.5→4.5 | 0.998 | 0.998 | 19/20 | -0.239 |
| Financial log2 span | 3.0→2.0 | 0.997 | 0.996 | 20/20 | -0.008 |
| Financial log2 span | 3.0→4.0 | 0.997 | 0.998 | 19/20 | +0.005 |
| Purchase eff span | 0.8→0.6 | 1.0 | 1.0 | 20/20 | +0.0 |
| Purchase eff span | 0.8→1.0 | 1.0 | 1.0 | 20/20 | +0.0 |
| Free-transfer MV cost share | 0.55→0.35 | 0.998 | 0.999 | 19/20 | +0.025 |
| Free-transfer MV cost share | 0.55→0.75 | 0.998 | 0.999 | 20/20 | -0.025 |

Lowest Spearman ρ across all perturbations: **0.969**. Rankings are **robust** — every perturbation keeps ρ high.