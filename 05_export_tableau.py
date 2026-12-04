"""Step 5 - one flat CSV for the Tableau dashboard.

Hourly rows with a valid PM2.5 value, plus the daily mean / model prediction of that day
repeated on each hour (so one data source can drive hourly AND daily charts).
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
hourly = pd.read_csv(ROOT / "data/clean/almaty_hourly.csv")
daily = pd.read_csv(ROOT / "data/clean/almaty_daily.csv")[["date", "pm25", "mixing_height_m", "temp_c", "wind_ms"]]
daily.columns = ["date", "daily_pm25", "daily_mixing_height_m", "daily_temp_c", "daily_wind_ms"]
pred = pd.read_csv(ROOT / "outputs/predictions_daily.csv").rename(columns={"pm25_predicted": "daily_pm25_predicted"})

df = hourly.dropna(subset=["pm25"]).merge(daily, on="date", how="left").merge(pred, on="date", how="left")
# weather of days without a valid daily PM2.5 would only confuse the daily charts
df.loc[df["daily_pm25"].isna(), ["daily_mixing_height_m", "daily_temp_c", "daily_wind_ms"]] = None
df["month_name"] = pd.to_datetime(df["date"]).dt.strftime("%b")
df = df.drop(columns=["time_utc", "above_who_15"])

(ROOT / "tableau").mkdir(exist_ok=True)
df.to_csv(ROOT / "tableau/almaty_air_tableau.csv", index=False)
assert df["pm25"].notna().all() and len(df) == hourly["pm25"].notna().sum()
print(df.shape, list(df.columns))
