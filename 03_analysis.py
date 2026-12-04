"""Step 3 - analysis: summary statistics, group-by, pivot table, correlations, statistical tests.

All numbers used in the report are printed and saved to outputs/analysis_results.txt.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).parent
OUT = ROOT / "outputs"
FIG = OUT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

hourly = pd.read_csv(ROOT / "data/clean/almaty_hourly.csv", parse_dates=["time_local"])
daily = pd.read_csv(ROOT / "data/clean/almaty_daily.csv", parse_dates=["date"])
d = daily.dropna(subset=["pm25"]).copy()  # valid days only

report = open(OUT / "analysis_results.txt", "w")


def say(*a):
    text = " ".join(str(x) for x in a)
    print(text)
    report.write(text + "\n")


# ------------------------------------------------ Q1. How bad is the air, and when?
say("=== Q1. Summary statistics (daily mean PM2.5, µg/m³) ===")
say(d["pm25"].describe().round(1).to_string())
say(f"skewness = {d['pm25'].skew():.2f}  (strong right tail -> median and log scale are safer than the mean)")
say(f"days above WHO 24h guideline (15): {d['exceeds_who'].mean():.1%}")
say(f"days above 35 (unhealthy for sensitive groups): {(d['pm25'] > 35).mean():.1%}")

say("\n=== Group-by: season ===")
by_season = d.groupby("season")["pm25"].agg(["count", "mean", "median", "max"]).round(1)
by_season["pct_days_above_who"] = (d.groupby("season")["exceeds_who"].mean() * 100).round(1)
say(by_season.loc[["Winter", "Spring", "Summer", "Autumn"]].to_string())

say("\n=== Group-by: year (only months present in every year would be fair - see coverage) ===")
by_year = d.groupby("year").agg(valid_days=("pm25", "count"), mean=("pm25", "mean"), median=("pm25", "median")).round(1)
say(by_year.to_string())
# Fair year comparison: winter (Dec-Feb) only, labelled by the year of January
w = d[d["season"] == "Winter"].copy()
w["winter_of"] = np.where(w["month"] == 12, w["year"] + 1, w["year"])
say("\nWinter-only mean by winter (Dec-Feb):")
say(w.groupby("winter_of")["pm25"].agg(["count", "mean", "median"]).round(1).to_string())

say("\n=== Pivot table: mean PM2.5 by hour of day (rows) and month (columns) ===")
pivot = hourly.pivot_table(index="hour", columns="month", values="pm25", aggfunc="mean").round(0)
say(pivot.to_string())
pivot.to_csv(OUT / "pivot_hour_month.csv")

# ------------------------------------------------ Q2. Does the heating season matter?
say("\n=== Q2. Heating season vs no heating ===")
heat = d.loc[d["heating_season"] == "Heating season", "pm25"]
cold_off = d.loc[d["heating_season"] == "No heating", "pm25"]
say(f"heating: n={len(heat)}, mean={heat.mean():.1f}, median={heat.median():.1f}")
say(f"no heating: n={len(cold_off)}, mean={cold_off.mean():.1f}, median={cold_off.median():.1f}")
# The data are skewed, so: Mann-Whitney (no normality assumption) + Welch t-test on log values
u = stats.mannwhitneyu(heat, cold_off, alternative="greater")
t = stats.ttest_ind(np.log1p(heat), np.log1p(cold_off), equal_var=False)
# effect size: probability that a random heating day is dirtier than a random non-heating day
auc = u.statistic / (len(heat) * len(cold_off))
say(f"Mann-Whitney U p={u.pvalue:.2e}; Welch t on log(pm25) t={t.statistic:.1f}, p={t.pvalue:.2e}")
say(f"effect size: P(heating day > non-heating day) = {auc:.2f}; ratio of medians = {heat.median() / cold_off.median():.1f}x")

# ------------------------------------------------ Q3. Which weather goes with smog?
say("\n=== Q3. Spearman correlations with daily PM2.5 ===")
wx_cols = ["temp_c", "wind_ms", "calm_hours", "mixing_height_m", "humidity_pct", "pressure_hpa", "precip_mm", "snow_depth_m"]
hs = d[d["heating_season"] == "Heating season"]
corr = pd.DataFrame({
    "all_days": [stats.spearmanr(d[c], d["pm25"], nan_policy="omit").statistic for c in wx_cols],
    # inside the heating season only: removes the trivial 'winter is cold AND dirty' effect
    "heating_season_only": [stats.spearmanr(hs[c], hs["pm25"], nan_policy="omit").statistic for c in wx_cols],
}, index=wx_cols).round(2)
say(corr.to_string())
corr.to_csv(OUT / "correlations.csv")

say("\nHeating-season days split by mixing height (shallow = below the heating-season median):")
hs_all = hs  # keep every heating-season day for Q4
hs = hs.dropna(subset=["mixing_height_m"])
hs = hs.assign(air_layer=np.where(hs["mixing_height_m"] < hs["mixing_height_m"].median(), "shallow", "deep"))
say(hs.groupby("air_layer")["pm25"].agg(["count", "mean", "median"]).round(1).to_string())
say("Same split by wind (calm = daily mean wind < 1.5 m/s) - almost no difference:")
say(hs.groupby(np.where(hs["wind_ms"] < 1.5, "calm", "windy"))["pm25"].agg(["count", "mean", "median"]).round(1).to_string())

# ------------------------------------------------ Q4. Is it traffic? weekday vs weekend
say("\n=== Q4. Weekday vs weekend (heating season only, to compare like with like) ===")
wk, we = hs_all.loc[hs_all["is_weekend"] == 0, "pm25"], hs_all.loc[hs_all["is_weekend"] == 1, "pm25"]
mw = stats.mannwhitneyu(wk, we)
say(f"weekday median={wk.median():.1f} (n={len(wk)}), weekend median={we.median():.1f} (n={len(we)}), Mann-Whitney p={mw.pvalue:.3f}")

say("\n=== Chi-square: is a 'dirty day' (>35) independent of a shallow mixing layer? (heating season) ===")
table = pd.crosstab(hs["air_layer"], hs["pm25"] > 35)
chi = stats.chi2_contingency(table)
say(table.to_string())
say(f"chi2={chi.statistic:.1f}, p={chi.pvalue:.2e}")

say("\nCaveat: neighbouring days are not independent (smog episodes last several days), "
    "so real p-values are larger than printed. The effect sizes are what matter.")
report.close()

# ------------------------------------------------ Figures for the report / slides
plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False})

fig, ax = plt.subplots(figsize=(9, 3.5))
monthly = d.set_index("date")["pm25"].resample("MS").agg(["mean", "count"])
monthly.loc[monthly["count"] < 15, "mean"] = np.nan  # hide months with under 15 valid days
ax.plot(monthly.index, monthly["mean"], marker="o", ms=3, color="#b5451b")
ax.axhline(15, ls="--", color="gray"); ax.text(monthly.index[0], 17, "WHO daily guideline 15", color="gray", fontsize=8)
ax.set(title="Almaty monthly mean PM2.5 - every winter the air turns unhealthy", ylabel="µg/m³")
fig.tight_layout(); fig.savefig(FIG / "1_monthly_trend.png"); plt.close(fig)

fig, ax = plt.subplots(figsize=(8, 4.5))
im = ax.imshow(pivot.values, aspect="auto", cmap="YlOrRd")
ax.set(xticks=range(12), xticklabels=pivot.columns, yticks=range(0, 24, 3), yticklabels=range(0, 24, 3),
       xlabel="month", ylabel="hour of day (local)", title="Mean PM2.5 by hour and month")
fig.colorbar(im, label="µg/m³"); fig.tight_layout(); fig.savefig(FIG / "2_heatmap_hour_month.png"); plt.close(fig)

fig, ax = plt.subplots(figsize=(6, 4))
ax.boxplot([np.log10(cold_off + 1), np.log10(heat + 1)], tick_labels=["No heating", "Heating season"])
ax.set_yticks(np.log10([6, 16, 36, 101, 301])); ax.set_yticklabels([5, 15, 35, 100, 300])
ax.set(title="Daily PM2.5: heating season vs rest of the year", ylabel="µg/m³ (log scale)")
fig.tight_layout(); fig.savefig(FIG / "3_heating_boxplot.png"); plt.close(fig)

fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
for ax, col, lab in zip(axes, ["temp_c", "mixing_height_m"], ["mean temperature, °C", "mean mixing height, m"]):
    ax.scatter(hs[col], hs["pm25"], s=8, alpha=0.4, color="#b5451b")
    ax.set(xlabel=lab, yscale="log")
axes[0].set_ylabel("daily PM2.5, µg/m³ (log)")
fig.suptitle("Heating season: cold, shallow air layer = dirty air"); fig.tight_layout()
fig.savefig(FIG / "4_weather_scatter.png"); plt.close(fig)

if d.empty:
    sys.exit("no valid days - check step 2")
