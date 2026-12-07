"""Step 3 - questions, numbers and charts.

Q1  Is the region getting more seismically active, or are we just recording more?
Q2  Do the two catalogues agree about the same earthquake?
Q3  How large and how deep are the earthquakes, and are the two related?
Q4  Which cities have the most people close to past strong earthquakes?
Outputs: figures/*.png, data/clean/*.csv tables, data/clean/analysis_summary.json
"""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import stats
from common import CLEAN, FIG, ALMATY, M_COMPLETE, haversine

BLUE, ORANGE, AQUA, INK, INK2, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e7e7e7"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#c2c2c2", "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True,
                     "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
                     "savefig.dpi": 160, "savefig.bbox": "tight", "legend.frameon": False})

cat = pd.read_csv(CLEAN / "catalog_clean.csv", parse_dates=["time"])
cities = pd.read_csv(CLEAN / "cities_clean.csv")
S = {}   # every number quoted in the report is stored here

# ------------------------------------------------ summary statistics
S["n_events"] = len(cat)
S["by_source"] = cat["source"].value_counts().to_dict()
S["mag_describe"] = cat["mag"].describe().round(2).to_dict()
real_depth = cat[~cat["depth_fixed"] & cat["depth_km"].notna()]
S["depth_describe_measured_only"] = real_depth["depth_km"].describe().round(1).to_dict()
S["largest"] = cat.nlargest(5, "mag")[["time", "mag", "place", "dist_almaty_km"]].astype(str).to_dict("records")

# ------------------------------------------------ Q1 counts over time
# group-by: events per year - everything recorded vs USGS magnitude 4.7+.
# USGS M4.7+ (the completeness magnitude, see below) is the one series measured the same way for the whole period.
yearly = cat.groupby("year").agg(all_events=("mag", "size"),
                                 mc_plus=("mag_usgs", lambda m: (m >= M_COMPLETE).sum()),
                                 max_mag=("mag", "max")).reset_index()
yearly = yearly[yearly["year"] < 2026]         # 2026 is incomplete (ends 1 Dec)
yearly.to_csv(CLEAN / "table_yearly.csv", index=False)
# pivot table: decade x magnitude class
cat["decade"] = (cat["year"] // 10 * 10).astype(str) + "s"
pivot = cat.pivot_table(index="decade", columns="mag_class", values="mag", aggfunc="size", fill_value=0, observed=False)
pivot.to_csv(CLEAN / "table_decade_by_magclass.csv")
print(pivot)

r_all = stats.spearmanr(yearly["year"], yearly["all_events"])
r_45 = stats.spearmanr(yearly["year"], yearly["mc_plus"])
S["trend_all_events_spearman"] = {"rho": round(r_all[0], 3), "p": float(f"{r_all[1]:.2g}")}
S["trend_usgs_m47_spearman"] = {"rho": round(r_45[0], 3), "p": float(f"{r_45[1]:.2g}")}
# are yearly M4.7+ counts Poisson (independent) or clustered? variance/mean = 1 for Poisson
S["usgs_m47_yearly_mean"] = round(yearly["mc_plus"].mean(), 2)
S["usgs_m47_dispersion_index"] = round(yearly["mc_plus"].var() / yearly["mc_plus"].mean(), 2)

fig, ax = plt.subplots(1, 2, figsize=(11, 3.6))
ax[0].bar(yearly["year"], yearly["all_events"], color=BLUE, width=0.8)
ax[0].set_title("All recorded earthquakes per year"); ax[0].set_ylabel("events")
ax[1].bar(yearly["year"], yearly["mc_plus"], color=ORANGE, width=0.8)
ax[1].set_title("USGS magnitude 4.7+ only per year"); ax[1].set_ylabel("events")
for a in ax: a.grid(axis="x", visible=False)
fig.savefig(FIG / "01_events_per_year.png"); plt.close(fig)

# ------------------------------------------------ completeness and b-value
# Gutenberg-Richter: log10 N(>=M) = a - b*M. Mc = smallest magnitude recorded completely.
def mc_b(m):
    m = np.round(m.dropna().values, 1)
    bins = np.arange(m.min(), m.max() + 0.1, 0.1)
    h, _ = np.histogram(m, bins=np.append(bins, bins[-1] + 0.1) - 0.05)
    mc = round(bins[h.argmax()] + 0.2, 1)                 # maximum curvature + 0.2 correction
    mm = m[m >= mc - 1e-9]
    b = np.log10(np.e) / (mm.mean() - (mc - 0.05))        # Aki maximum likelihood
    return mc, round(b, 2), len(mm), round(b / np.sqrt(len(mm)), 2)
# b is only meaningful for one homogeneous network, so it is fitted on USGS magnitudes.
# For the mixed 2005+ catalogue we report Mc only: the curve has a kink (see figure).
for label, sub in (("USGS 1973-2003", cat[(cat.year >= 1973) & (cat.year <= 2003)]["mag_usgs"]),
                   ("USGS 2004-2026", cat[cat.year >= 2004]["mag_usgs"])):
    mc, b, n, se = mc_b(sub)
    S[f"completeness {label}"] = {"Mc": mc, "b_value": b, "b_se": se, "n_above_Mc": n}
S["Mc unified 2005-2026 (USGS + EMSC)"] = mc_b(cat[cat.year >= 2005]["mag"])[0]

fig, ax = plt.subplots(figsize=(5.5, 3.8))
for (label, sub), col in zip((("1973-2003", cat[(cat.year >= 1973) & (cat.year <= 2003)]),
                              ("2005-2026", cat[cat.year >= 2005])), (BLUE, ORANGE)):
    ms = np.arange(1.5, 7.3, 0.1)
    ax.plot(ms, [(sub["mag"] >= x - 1e-9).sum() for x in ms], color=col, lw=2, label=label)
ax.set_yscale("log"); ax.set_xlabel("magnitude M"); ax.set_ylabel("events with magnitude >= M")
ax.set_title("Small earthquakes were not recorded before 2004"); ax.legend()
fig.savefig(FIG / "02_frequency_magnitude.png"); plt.close(fig)

# ------------------------------------------------ Q2 do the catalogues agree?
both = cat[cat["source"] == "both"].copy()
t = stats.ttest_rel(both["mag_usgs"], both["mag_emsc"])
w = stats.wilcoxon(both["mag_diff"][both["mag_diff"] != 0])
S["catalogue_agreement"] = {
    "n_matched": len(both),
    "mean_mag_diff_usgs_minus_emsc": round(both["mag_diff"].mean(), 3),
    "sd_mag_diff": round(both["mag_diff"].std(), 3),
    "paired_t": round(t.statistic, 2), "paired_t_p": float(f"{t.pvalue:.2g}"),
    "wilcoxon_p": float(f"{w.pvalue:.2g}"),
    "share_abs_diff_ge_0.3": round((both["mag_diff"].abs() >= 0.3).mean(), 3),
    "pearson_r": round(both["mag_usgs"].corr(both["mag_emsc"]), 3),
    "median_location_diff_km": round(both["loc_diff_km"].median(), 1),
    "p90_location_diff_km": round(both["loc_diff_km"].quantile(0.9), 1)}
# group-by: disagreement by magnitude scale used by USGS
S["mag_diff_by_usgs_scale"] = both.groupby("mag_family")["mag_diff"].agg(["size", "mean", "std"]).round(3).to_dict("index")
rec = cat[(cat.year >= 2005) & (cat.mag >= 4.5)]
S["m45_since_2005_share_by_source"] = rec["source"].value_counts(normalize=True).round(3).to_dict()

fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
ax[0].scatter(both["mag_emsc"], both["mag_usgs"], s=14, color=BLUE, alpha=0.45, edgecolor="white", lw=0.3)
ax[0].plot([2.5, 7.3], [2.5, 7.3], color=INK2, lw=1, ls="--")
ax[0].set_xlabel("EMSC magnitude"); ax[0].set_ylabel("USGS magnitude")
ax[0].set_title("Same earthquake, two magnitudes")
ax[1].hist(both["mag_diff"], bins=np.arange(-1.55, 1.6, 0.1), color=BLUE, rwidth=0.9)
ax[1].axvline(0, color=INK2, lw=1, ls="--"); ax[1].set_xlabel("USGS minus EMSC magnitude"); ax[1].set_ylabel("events")
ax[1].set_title("Magnitude difference")
fig.savefig(FIG / "03_catalogue_agreement.png"); plt.close(fig)

# ------------------------------------------------ Q3 correlations
num = real_depth[["mag", "depth_km", "dist_almaty_km", "pop_within_100km", "year"]]
corr = num.corr(method="spearman").round(2)
corr.to_csv(CLEAN / "table_correlations.csv"); print(corr)
S["corr_mag_depth_spearman_measured_depths"] = corr.loc["mag", "depth_km"]
S["corr_mag_depth_if_default_depths_kept"] = round(cat[["mag", "depth_km"]].corr(method="spearman").iloc[0, 1], 2)

fig, ax = plt.subplots(figsize=(5.5, 3.8))
ax.hist(cat["depth_km"].dropna(), bins=np.arange(0, 82, 2), color="#c2c2c2", rwidth=0.9, label="all depths (with agency defaults)")
ax.hist(real_depth["depth_km"], bins=np.arange(0, 82, 2), color=BLUE, rwidth=0.9, label="measured depths only")
ax.set_xlabel("depth, km"); ax.set_ylabel("events"); ax.legend()
ax.set_title("Spikes at 0-2, 10, 33 and 35 km are default values")
fig.savefig(FIG / "04_depth_defaults.png"); plt.close(fig)

# ------------------------------------------------ Q4 exposure by city
big = cat[cat["mag"] >= 5].copy()
D = haversine(cities["lat"].values[:, None], cities["lon"].values[:, None], big["lat"].values[None, :], big["lon"].values[None, :])
cities["m5_within_100km_since_1970"] = (D <= 100).sum(1)
cities["nearest_m5_km"] = D.min(1).round(0)
cities["largest_within_100km"] = pd.DataFrame(np.where(D <= 100, big["mag"].values[None, :], np.nan)).max(axis=1).values
cities.to_csv(CLEAN / "cities_exposure.csv", index=False)
top = cities[cities["population"] >= 100_000].sort_values("m5_within_100km_since_1970", ascending=False)
print(top.head(12).to_string())
S["city_exposure_top"] = top.head(10)[["city", "country", "population", "m5_within_100km_since_1970", "largest_within_100km"]].to_dict("records")
S["almaty"] = cities[cities["city"] == "Almaty"].iloc[0][["population", "m5_within_100km_since_1970", "largest_within_100km", "nearest_m5_km"]].to_dict()
S["m5_total"] = len(big)

fig, ax = plt.subplots(figsize=(7.5, 5.6))
small = cat[cat["mag"] < 5]
ax.scatter(small["lon"], small["lat"], s=3, color="#9dc8f7", alpha=0.5, lw=0)
ax.scatter(big["lon"], big["lat"], s=(big["mag"] - 4) ** 2.6 * 14, color=ORANGE, alpha=0.75, edgecolor="white", lw=0.6)
c = cities[cities["population"] >= 300_000]
ax.scatter(c["lon"], c["lat"], marker="s", s=28, color=INK, zorder=5)
for _, r in c.iterrows():
    ax.annotate(r["city"], (r["lon"], r["lat"]), xytext=(5, 4), textcoords="offset points", fontsize=9, weight="bold")
ax.scatter([], [], s=3 * 6, color="#9dc8f7", label="below magnitude 5"); ax.scatter([], [], s=60, color=ORANGE, label="magnitude 5+ (size = magnitude)")
ax.scatter([], [], marker="s", s=28, color=INK, label="city over 300,000 people")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, fontsize=8); ax.set_xlabel("longitude"); ax.set_ylabel("latitude")
ax.set_aspect(1 / np.cos(np.radians(ALMATY[0]))); ax.set_title("Earthquakes within 500 km of Almaty, 1970-2026")
fig.savefig(FIG / "05_map.png"); plt.close(fig)

json.dump(S, open(CLEAN / "analysis_summary.json", "w"), indent=1, default=str)
print(json.dumps(S, indent=1, default=str))
