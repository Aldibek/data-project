"""Step 4 - advanced part: can weather alone predict a day's PM2.5?

Why: if a weather forecast can predict smog, the city can warn people a day ahead.
Models from dumb to smart, evaluated on the LAST 12 months (never seen in training):
  0a. baseline - average PM2.5 of that calendar month (pure seasonality, no weather)
  0b. baseline - persistence: tomorrow = today
  1. linear    - linear regression on weather
  2. boosting  - gradient boosting on weather + calendar (non-linear, handles missing values)
  3. boosting  - same + yesterday's measured PM2.5 (what a real next-day warning system would know)
Target is log(1 + PM2.5) because PM2.5 is strongly right-skewed; errors are reported in µg/m³.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import TimeSeriesSplit, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).parent
OUT = ROOT / "outputs"
daily = pd.read_csv(ROOT / "data/clean/almaty_daily.csv", parse_dates=["date"])
d = daily.dropna(subset=["pm25"]).sort_values("date").reset_index(drop=True)

WEATHER = ["temp_c", "temp_min_c", "humidity_pct", "pressure_hpa", "wind_ms", "calm_hours",
           "mixing_height_m", "precip_mm", "snow_depth_m"]
d["day_of_year_sin"] = np.sin(2 * np.pi * d["date"].dt.dayofyear / 365.25)  # season as a smooth cycle
d["day_of_year_cos"] = np.cos(2 * np.pi * d["date"].dt.dayofyear / 365.25)
FEATURES = WEATHER + ["day_of_year_sin", "day_of_year_cos", "is_weekend"]
# yesterday's PM2.5 - only when yesterday really is the previous calendar day and was valid
prev = d.set_index("date")["pm25"]
d["pm25_yesterday"] = (d["date"] - pd.Timedelta(days=1)).map(prev)
d["log_pm25_yesterday"] = np.log1p(d["pm25_yesterday"])

# Time-based split: a random split would leak (neighbouring days look alike).
cut = d["date"].max() - pd.DateOffset(years=1)
train, test = d[d["date"] <= cut], d[d["date"] > cut]
y_train, y_test = np.log1p(train["pm25"]), test["pm25"]
print(f"train: {len(train)} days up to {cut:%Y-%m-%d} | test: {len(test)} days after")

models = {
    "1. linear regression (weather)": (
        make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LinearRegression()), WEATHER),
    "2. gradient boosting (weather + calendar)": (
        HistGradientBoostingRegressor(max_depth=4, learning_rate=0.05, max_iter=300, random_state=0), FEATURES),
    "3. gradient boosting (+ yesterday's PM2.5)": (
        HistGradientBoostingRegressor(max_depth=4, learning_rate=0.05, max_iter=300, random_state=0),
        FEATURES + ["log_pm25_yesterday"]),
}

# Baseline: monthly mean of the training period
month_mean = train.groupby("month")["pm25"].mean()
pred = {"0a. baseline (monthly mean)": test["month"].map(month_mean).values,
        # persistence; if yesterday is missing fall back to the monthly mean
        "0b. baseline (same as yesterday)": test["pm25_yesterday"].fillna(test["month"].map(month_mean)).values}
all_pred = {}
for name, (model, cols) in models.items():
    # sanity check inside the training period: 5 expanding time folds
    cv = cross_val_score(model, train[cols], y_train, cv=TimeSeriesSplit(5), scoring="r2")
    print(f"{name}: CV R2(log) = {cv.mean():.2f} +/- {cv.std():.2f}")
    model.fit(train[cols], y_train)
    pred[name] = np.expm1(model.predict(test[cols]))
    all_pred[name] = np.expm1(model.predict(d[cols]))

rows = []
for name, p in pred.items():
    smog_true, smog_pred = y_test > 35, p > 35  # 'smog day' = above 35 µg/m³
    rows.append({
        "model": name,
        "MAE_ugm3": mean_absolute_error(y_test, p),
        "RMSE_ugm3": np.sqrt(np.mean((y_test - p) ** 2)),
        "R2": r2_score(y_test, p),
        "smog_days_caught_pct": 100 * (smog_true & smog_pred).sum() / smog_true.sum(),
        "false_alarms_pct": 100 * (~smog_true & smog_pred).sum() / max(smog_pred.sum(), 1),
    })
metrics = pd.DataFrame(rows).round(2)
print("\nTest set (last 12 months):\n", metrics.to_string(index=False))
metrics.to_csv(OUT / "model_metrics.csv", index=False)

# Which inputs does the best model rely on? Shuffle one column at a time and see how much worse it gets.
BEST = "3. gradient boosting (+ yesterday's PM2.5)"
best, cols = models[BEST]
imp = permutation_importance(best, test[cols], np.log1p(y_test), n_repeats=20, random_state=0)
importance = pd.DataFrame({"feature": cols, "importance": imp.importances_mean,
                           "std": imp.importances_std}).sort_values("importance", ascending=False).round(3)
print("\nPermutation importance (drop in R2 on test):\n", importance.to_string(index=False))
importance.to_csv(OUT / "feature_importance.csv", index=False)

# The linear model is the easiest to explain: standardized coefficients on log(PM2.5).
# exp(coef) - 1 = % change of PM2.5 when the feature rises by one standard deviation.
LINEAR = "1. linear regression (weather)"
lin = models[LINEAR][0]
coef = pd.DataFrame({"feature": WEATHER, "coef_log": lin[-1].coef_})
coef["pct_change_per_1sd"] = (np.expm1(coef["coef_log"]) * 100).round(1)
coef = coef.sort_values("coef_log").round(3)
print("\nLinear model, standardized coefficients:\n", coef.to_string(index=False))
coef.to_csv(OUT / "linear_coefficients.csv", index=False)

# Validity check: are errors bigger on dirty days? (they are - say so in the report)
resid = y_test - pred[BEST]
print("\nMean error by true level:")
print(resid.groupby(pd.cut(y_test, [0, 15, 35, 75, 500]), observed=True).agg(["count", "mean"]).round(1).to_string())

out = d[["date"]].assign(
    pm25_predicted=all_pred[LINEAR].round(1),  # the linear model generalised best
    model_set=np.where(d["date"] <= cut, "train", "test"))
out.to_csv(OUT / "predictions_daily.csv", index=False)
