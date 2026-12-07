"""Step 4 - advanced part: can a model forecast where the next earthquake is likely?

Honest framing: nobody can predict the time and place of a specific earthquake.
What can be estimated is a probability. Unit of prediction:
    one 1 x 1 degree map cell in one calendar month
Target:
    1 if USGS lists at least one magnitude >= 4.7 earthquake in that cell that month
Baseline:   the cell's own historical rate (share of past months with an event)
Improved:   logistic regression and gradient boosting on recent-activity features
Split:      by time, never random - train 1978-2012, test 2013-2026
All features use only months BEFORE the month being predicted (no leakage).
"""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
from sklearn.inspection import permutation_importance
from sklearn.base import clone
from common import CLEAN, FIG, TAB, ALMATY, RADIUS_KM, M_COMPLETE, haversine

BLUE, ORANGE, AQUA, INK2 = "#257de0", "#f47230", "#00b894", "#666666"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#e7e7e7", "axes.axisbelow": True,
                     "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
                     "savefig.dpi": 160, "savefig.bbox": "tight", "legend.frameon": False})

cat = pd.read_csv(CLEAN / "catalog_clean.csv")
ev = cat[(cat["mag_usgs"] >= M_COMPLETE) & (cat["year"] >= 1973)].copy()
print(f"target events: {len(ev)} USGS M>={M_COMPLETE} earthquakes since 1973")

# ---------------------------------------------------------------- grid
lats = np.arange(np.floor(ALMATY[0] - 5), np.ceil(ALMATY[0] + 5))
lons = np.arange(np.floor(ALMATY[1] - 7), np.ceil(ALMATY[1] + 7))
cells = pd.DataFrame([(la, lo) for la in lats for lo in lons], columns=["lat0", "lon0"])
cells["lat_c"], cells["lon_c"] = cells["lat0"] + 0.5, cells["lon0"] + 0.5
cells = cells[haversine(cells["lat_c"], cells["lon_c"], *ALMATY) <= RADIUS_KM].reset_index(drop=True)
cells["cell"] = cells["lat0"].astype(int).astype(str) + "N_" + cells["lon0"].astype(int).astype(str) + "E"
cid = {(r.lat0, r.lon0): i for i, r in cells.iterrows()}
C = len(cells)

months = pd.period_range("1973-01", "2026-11", freq="M")      # last complete month in the data
T = len(months)
mid = {m: i for i, m in enumerate(months)}
ev["m"] = pd.PeriodIndex(ev["month"], freq="M")
ev["c"] = [cid.get((np.floor(a), np.floor(b)), -1) for a, b in zip(ev["lat"], ev["lon"])]
ev = ev[(ev["c"] >= 0) & ev["m"].isin(months)]

N = np.zeros((T, C)); MX = np.zeros((T, C))                    # count and max magnitude per month, cell
for m, c, mag in zip(ev["m"], ev["c"], ev["mag_usgs"]):
    N[mid[m], c] += 1; MX[mid[m], c] = max(MX[mid[m], c], mag)
Y = (N > 0).astype(int)
print(f"grid: {C} cells x {T} months, {Y.mean():.2%} of cell-months have an event")

# neighbours = the 8 surrounding cells
NB = np.zeros((C, C))
for i, a in cells.iterrows():
    for j, b in cells.iterrows():
        if i != j and abs(a.lat0 - b.lat0) <= 1 and abs(a.lon0 - b.lon0) <= 1:
            NB[i, j] = 1
Nn = N @ NB.T; MXn = np.stack([np.where(NB[i] > 0, MX, 0).max(1) for i in range(C)], 1)

def past_sum(A, k):
    """sum over the k months before each month (current month excluded)"""
    cs = np.vstack([np.zeros((1, A.shape[1])), np.cumsum(A, 0)])
    idx = np.arange(A.shape[0])
    return cs[idx] - cs[np.maximum(idx - k, 0)]
def past_max(A, k):
    out = np.zeros_like(A)
    for t in range(1, A.shape[0]):
        out[t] = A[max(0, t - k):t].max(0)
    return out

since = np.zeros((T, C)); last = np.full(C, -600.0)
for t in range(T):
    since[t] = np.minimum(t - last, 600); last = np.where(Y[t] > 0, t, last)
hist_rate = past_sum(Y, T) / np.maximum(np.arange(T)[:, None], 1)      # expanding, past only

F = {"n_1m": past_sum(N, 1), "n_3m": past_sum(N, 3), "n_12m": past_sum(N, 12), "n_60m": past_sum(N, 60),
     "maxmag_12m": past_max(MX, 12), "months_since_last": since, "hist_rate": hist_rate,
     "neigh_n_3m": past_sum(Nn, 3), "neigh_n_12m": past_sum(Nn, 12), "neigh_maxmag_3m": past_max(MXn, 3)}
feats = list(F)
panel = pd.DataFrame({k: v.ravel() for k, v in F.items()})
panel["y"] = Y.ravel()
panel["month"] = np.repeat(months.astype(str), C)
panel["year"] = np.repeat(months.year, C)
panel["cell"] = np.tile(cells["cell"].values, T)
panel["lat_c"] = np.tile(cells["lat_c"].values, T); panel["lon_c"] = np.tile(cells["lon_c"].values, T)
for k in ("n_1m", "n_3m", "n_12m", "n_60m", "neigh_n_3m", "neigh_n_12m"):
    panel[k] = np.log1p(panel[k])                               # counts are heavy-tailed
panel = panel[panel["year"] >= 1978].reset_index(drop=True)     # first 5 years only warm up the features

train, test = panel[panel["year"] <= 2012], panel[panel["year"] >= 2013]
print(f"train {len(train)} rows ({train.y.sum()} positives), test {len(test)} rows ({test.y.sum()} positives)")

# ---------------------------------------------------------------- models
models = {
    "logistic regression": make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000)),
    "gradient boosting": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150,
                                                        min_samples_leaf=100, l2_regularization=1.0, random_state=0),
}
# model choice is made on a validation period inside the training years (2005-2012),
# so the test years are never used to pick the winner
tr0, va = train[train["year"] <= 2004], train[train["year"] >= 2005]
val = {n: average_precision_score(va["y"], clone(m).fit(tr0[feats], tr0["y"]).predict_proba(va[feats])[:, 1]) for n, m in models.items()}
val["baseline: historical rate"] = average_precision_score(va["y"], va["hist_rate"])
best = max(models, key=val.get)
print("validation PR-AUC:", val, "-> chosen:", best)

pred = {"baseline: historical rate": test["hist_rate"].clip(1e-4, 1).values}
for name, m in models.items():
    m.fit(train[feats], train["y"]); pred[name] = m.predict_proba(test[feats])[:, 1]

def metrics(y, p, p_ref=None):
    k = max(1, int(0.05 * len(y))); top = np.argsort(-p)[:k]
    out = {"roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p), "brier": brier_score_loss(y, p),
           "recall_top5pct": y[top].sum() / y.sum(), "precision_top5pct": y[top].mean()}
    if p_ref is not None:
        out["brier_skill_vs_baseline"] = 1 - out["brier"] / brier_score_loss(y, p_ref)
    return {k_: round(float(v), 4) for k_, v in out.items()}

y = test["y"].values; base = pred["baseline: historical rate"]
R = {"setup": {"cells": C, "months": T, "target": f"USGS M>={M_COMPLETE}", "positive_rate_test": round(float(y.mean()), 4),
               "train": "1978-2012", "test": "2013-2026", "n_test": len(y), "positives_test": int(y.sum())},
     "validation_pr_auc_2005_2012": {k: round(float(v), 4) for k, v in val.items()}, "chosen_model": best,
     "test": {n: metrics(y, p, None if n.startswith("baseline") else base) for n, p in pred.items()}}

# validity check 1: is the gain real? bootstrap over months (cells in one month are not independent)
rng = np.random.default_rng(0); tm = test["month"].values; um = np.unique(tm)
rows_by_m = {m: np.where(tm == m)[0] for m in um}
d = []
for _ in range(500):
    idx = np.concatenate([rows_by_m[m] for m in rng.choice(um, len(um))])
    if y[idx].sum() == 0: continue
    d.append(average_precision_score(y[idx], pred[best][idx]) - average_precision_score(y[idx], base[idx]))
R["bootstrap_pr_auc_gain_chosen_vs_baseline"] = {"mean": round(float(np.mean(d)), 4),
                                             "ci95": [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)]}

# validity check 2: does it only work because of the 2024 aftershock sequence?
keep = test["year"].values != 2024
R["test_without_2024"] = {n: metrics(y[keep], p[keep], None if n.startswith("baseline") else base[keep]) for n, p in pred.items()}

# validity check 3: the hard case - events with NO earthquake in the cell or its neighbours in the past 12 months
quiet = ((test["n_12m"] == 0) & (test["neigh_n_12m"] == 0)).values
surprise = quiet & (y == 1)
k = int(0.05 * len(y))
R["surprise_events"] = {"n": int(surprise.sum()), "share_of_all_test_events": round(float(surprise.sum() / y.sum()), 3)}
for n, p in pred.items():
    top = np.zeros(len(y), bool); top[np.argsort(-p)[:k]] = True
    R["surprise_events"][f"caught_in_top5pct | {n}"] = int((surprise & top).sum())
    R["test"][n]["roc_auc_quiet_cells_only"] = round(float(roc_auc_score(y[quiet], p[quiet])), 4)

# calibration: do predicted probabilities match observed frequencies?
cal = []
for n, p in pred.items():
    q = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False)
    g = pd.DataFrame({"p": p, "y": y, "bin": q}).groupby("bin").agg(predicted=("p", "mean"), observed=("y", "mean")).reset_index()
    g["model"] = n; cal.append(g)
cal = pd.concat(cal); cal.to_csv(CLEAN / "model_calibration.csv", index=False)

imp = permutation_importance(models[best], test[feats], y, scoring="average_precision", n_repeats=10, random_state=0)
imp = pd.Series(imp.importances_mean, feats).sort_values()
R["permutation_importance_chosen"] = imp.round(4).sort_values(ascending=False).to_dict()
R["logistic_coefficients_standardised"] = dict(zip(feats, models["logistic regression"][-1].coef_[0].round(3)))

fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
for (n, g), col in zip(cal.groupby("model", sort=False), (INK2, BLUE, ORANGE)):
    ax[0].plot(g["predicted"], g["observed"], marker="o", ms=5, lw=2, color=col, label=n)
ax[0].plot([0, 0.05], [0, 0.05], color="#c2c2c2", ls="--", lw=1)
ax[0].set_xlabel("predicted probability (10 equal groups)"); ax[0].set_ylabel("observed share with an earthquake")
ax[0].set_title("Calibration on 2013-2026"); ax[0].legend(fontsize=8)
ax[1].barh(imp.index, imp.values, color=BLUE, height=0.6); ax[1].grid(axis="y", visible=False)
ax[1].set_xlabel("drop in PR-AUC when the feature is shuffled"); ax[1].set_title(f"What the chosen model ({best}) relies on")
fig.savefig(FIG / "06_model_calibration_importance.png"); plt.close(fig)

json.dump(R, open(CLEAN / "model_metrics.json", "w"), indent=1)
print(json.dumps(R, indent=1))

# ------------------------------------------------ outputs for Tableau
out = test[["month", "year", "cell", "lat_c", "lon_c", "y"]].copy()
out["p_baseline"] = base.round(5); out["p_logistic"] = pred["logistic regression"].round(5); out["p_boosting"] = pred["gradient boosting"].round(5); out["p_chosen"] = pred[best].round(5)
out.to_csv(TAB / "model_test_predictions.csv", index=False)

# forecast for the month after the data ends: refit on everything, features built from data up to Nov 2026
final = clone(models[best]).fit(panel[feats], panel["y"])
def nxt(A, k, how="sum"):
    return A[-k:].sum(0) if how == "sum" else A[-k:].max(0)
since_next = np.minimum(T - last, 600)
fx = pd.DataFrame({"n_1m": np.log1p(nxt(N, 1)), "n_3m": np.log1p(nxt(N, 3)), "n_12m": np.log1p(nxt(N, 12)),
                   "n_60m": np.log1p(nxt(N, 60)), "maxmag_12m": nxt(MX, 12, "max"), "months_since_last": since_next,
                   "hist_rate": Y.mean(0), "neigh_n_3m": np.log1p(nxt(Nn, 3)), "neigh_n_12m": np.log1p(nxt(Nn, 12)),
                   "neigh_maxmag_3m": nxt(MXn, 3, "max")})
fc = cells[["cell", "lat_c", "lon_c"]].copy()
fc["forecast_month"] = "2026-12"
fc["p_baseline"] = fx["hist_rate"].round(5); fc["p_model"] = final.predict_proba(fx[feats])[:, 1].round(5)
fc["events_m47_since_1973"] = N.sum(0).astype(int); fc["events_last_12m"] = nxt(N, 12).astype(int)
fc["months_since_last"] = since_next.astype(int)
fc.sort_values("p_model", ascending=False).to_csv(TAB / "forecast_2026_12.csv", index=False)
print(fc.sort_values("p_model", ascending=False).head(8).to_string())
