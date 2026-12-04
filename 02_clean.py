"""Step 2 - clean both raw sources, join them, build features.

Every problem found in the raw data is counted and written to
outputs/cleaning_log.csv so the report can say exactly what was wrong and what we did.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
RAW, CLEAN, OUT = ROOT / "data" / "raw", ROOT / "data" / "clean", ROOT / "outputs"
CLEAN.mkdir(parents=True, exist_ok=True)
OUT.mkdir(exist_ok=True)

TZ = "Asia/Almaty"
log = []


def note(step, problem, action, rows):
    log.append({"step": step, "problem": problem, "action": action, "rows_affected": int(rows)})
    print(f"[{step}] {problem} -> {action}: {int(rows):,}")


# ---------------------------------------------------------------- PM2.5 (OpenAQ)
pm = pd.read_csv(RAW / "openaq_almaty_pm25_raw.csv", dtype=str)
n_raw = len(pm)
note("pm25", "raw rows loaded, every column is text", "start", n_raw)

# 1. Six of the ten columns never change (one station, one sensor) -> useless for analysis
constant = [c for c in pm.columns if pm[c].nunique() == 1]
note("pm25", f"constant columns {constant}", "dropped", len(constant))
pm = pm[["datetime", "value"]]

# 2. Text -> real types. errors='coerce' turns unparseable text into NaN instead of crashing
pm["pm25"] = pd.to_numeric(pm["value"], errors="coerce")
note("pm25", "non-numeric values", "set to NaN", pm["pm25"].isna().sum())

# 3. Timestamps mix two UTC offsets (+06:00 until March 2024, +05:00 after: Kazakhstan
#    moved to a single time zone). Comparing them as plain text/naive time would shift
#    half the data by one hour, so everything goes to UTC first.
offsets = pm["datetime"].str[-6:].value_counts()
note("pm25", f"mixed UTC offsets {offsets.to_dict()}", "converted to UTC", len(pm))
pm["time_utc"] = pd.to_datetime(pm["datetime"], utc=True)

# 4. Duplicated timestamps (same hour delivered twice) -> keep the first
dup = pm.duplicated("time_utc").sum()
note("pm25", "duplicate timestamps", "kept first", dup)
pm = pm.drop_duplicates("time_utc").set_index("time_utc").sort_index()[["pm25"]]

# 5. Negative concentrations are physically impossible (instrument noise around zero)
neg = (pm["pm25"] < 0).sum()
note("pm25", "negative PM2.5 (min %.0f)" % pm["pm25"].min(), "set to NaN", neg)
pm.loc[pm["pm25"] < 0, "pm25"] = np.nan

# 6. One-hour spikes: a value 100+ µg/m³ above BOTH neighbours and 3x bigger than them.
#    Real smog builds and decays over hours; a lone spike is a sensor glitch.
#    (New Year fireworks survive this rule because the neighbouring hours are high too.)
neigh = pd.concat([pm["pm25"].shift(1), pm["pm25"].shift(-1)], axis=1).max(axis=1)
spike = (pm["pm25"] - neigh > 100) & (pm["pm25"] > 3 * neigh)
note("pm25", "isolated one-hour spikes", "set to NaN", spike.sum())
pm.loc[spike, "pm25"] = np.nan

# 7. Missing hours are simply absent from the raw files -> build the full hourly grid
#    so that gaps become visible NaN rows instead of silently disappearing.
grid = pd.date_range(pm.index.min().floor("D"), pm.index.max().ceil("D") - pd.Timedelta(hours=1),
                     freq="h", tz="UTC", name="time_utc")
pm = pm.reindex(grid)
note("pm25", "hours missing from the raw files", "added as NaN rows", pm["pm25"].isna().sum() - neg - spike.sum())

# 8. Short gaps (1-2 hours) are filled by linear interpolation and flagged.
#    Long gaps (the monitor was offline for months in 2021-2022) are NOT invented.
is_na = pm["pm25"].isna()
gap_len = is_na.groupby((~is_na).cumsum()).transform("sum")  # length of the gap each NaN belongs to
short = is_na & (gap_len <= 2)
pm["pm25"] = pm["pm25"].where(~short, pm["pm25"].interpolate(limit_area="inside"))
pm["pm25_interpolated"] = short.astype(int)
note("pm25", "gaps of 1-2 hours", "linear interpolation (flagged)", short.sum())
note("pm25", "gaps longer than 2 hours", "left as NaN", pm["pm25"].isna().sum())

# ---------------------------------------------------------------- Weather (Open-Meteo)
wx_json = json.loads((RAW / "openmeteo_almaty_weather_raw.json").read_text())
wx = pd.DataFrame(wx_json["hourly"])  # nested JSON -> flat table
note("weather", "nested JSON, raw rows loaded", "flattened to table", len(wx))
wx["time_utc"] = pd.to_datetime(wx["time"], utc=True)  # API was asked for GMT
wx = wx.drop(columns="time").set_index("time_utc")
wx = wx.rename(columns={
    "temperature_2m": "temp_c", "relative_humidity_2m": "humidity_pct", "precipitation": "precip_mm",
    "snow_depth": "snow_depth_m", "surface_pressure": "pressure_hpa", "wind_speed_10m": "wind_kmh",
    "wind_direction_10m": "wind_dir_deg", "boundary_layer_height": "mixing_height_m"})
wx["wind_ms"] = (wx.pop("wind_kmh") / 3.6).round(2)  # km/h -> m/s (standard in meteorology)
note("weather", "wind speed in km/h", "converted to m/s", len(wx))
blh_na = wx["mixing_height_m"].isna()
note("weather", f"mixing height missing {wx.index[blh_na].min():%Y-%m-%d}..{wx.index[blh_na].max():%Y-%m-%d} (API gap)",
     "left as NaN (6 months is too long to interpolate)", blh_na.sum())

# ---------------------------------------------------------------- Join + features
df = pm.join(wx, how="left")  # left join: keep the PM2.5 timeline, attach weather by UTC hour
note("join", "rows without matching weather", "check", df["temp_c"].isna().sum())

local = df.index.tz_convert(TZ)
df.insert(0, "time_local", local.tz_localize(None))  # Tableau-friendly local wall-clock time
df["date"] = local.date
df["year"], df["month"], df["hour"] = local.year, local.month, local.hour
df["weekday"] = local.day_name()
df["is_weekend"] = (local.dayofweek >= 5).astype(int)
df["season"] = df["month"].map({12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring",
                                6: "Summer", 7: "Summer", 8: "Summer", 9: "Autumn", 10: "Autumn", 11: "Autumn"})
# Almaty central heating runs roughly mid-October to mid-April
md = df["month"] * 100 + local.day
df["heating_season"] = np.where((md >= 1015) | (md <= 415), "Heating season", "No heating")
df["wind_sector"] = pd.cut(df["wind_dir_deg"] % 360, [-1, 45, 135, 225, 315, 360],
                           labels=["N", "E", "S", "W", "N2"]).astype(str).replace("N2", "N")
df["calm"] = (df["wind_ms"] < 1).astype(int)  # under 1 m/s the air barely moves
# US EPA 2024 breakpoints for PM2.5 (µg/m³) - what the public sees as "AQI colour"
df["aqi_category"] = pd.cut(df["pm25"], [-0.1, 9, 35.4, 55.4, 125.4, 225.4, 1e4],
                            labels=["Good", "Moderate", "Unhealthy for sensitive", "Unhealthy",
                                    "Very unhealthy", "Hazardous"])
df["above_who_15"] = np.where(df["pm25"].isna(), np.nan, (df["pm25"] > 15).astype(float))  # WHO 24h guideline

# ---------------------------------------------------------------- Daily table
num = ["pm25", "temp_c", "humidity_pct", "pressure_hpa", "wind_ms", "mixing_height_m", "snow_depth_m"]
daily = df.groupby("date").agg(
    pm25=("pm25", "mean"), pm25_max=("pm25", "max"), valid_hours=("pm25", "count"),
    temp_c=("temp_c", "mean"), temp_min_c=("temp_c", "min"), humidity_pct=("humidity_pct", "mean"),
    pressure_hpa=("pressure_hpa", "mean"), wind_ms=("wind_ms", "mean"), calm_hours=("calm", "sum"),
    mixing_height_m=("mixing_height_m", "mean"), precip_mm=("precip_mm", "sum"),
    snow_depth_m=("snow_depth_m", "mean"),
    year=("year", "first"), month=("month", "first"), weekday=("weekday", "first"),
    is_weekend=("is_weekend", "first"), season=("season", "first"), heating_season=("heating_season", "first"),
).reset_index()
# A daily mean from a handful of hours is biased (pollution has a strong day/night cycle),
# so a day counts only with at least 18 of 24 valid hours (75% rule used by WHO/EPA).
bad_days = daily["valid_hours"] < 18
note("daily", "days with fewer than 18 valid hours", "daily PM2.5 set to NaN", bad_days.sum())
daily.loc[bad_days, ["pm25", "pm25_max"]] = np.nan
daily["exceeds_who"] = np.where(daily["pm25"].isna(), np.nan, (daily["pm25"] > 15).astype(float))
daily = daily.round(2)
note("daily", "valid days kept for analysis", "final", daily["pm25"].notna().sum())

df.round(2).to_csv(CLEAN / "almaty_hourly.csv", index_label="time_utc")
daily.to_csv(CLEAN / "almaty_daily.csv", index=False)
pd.DataFrame(log).to_csv(OUT / "cleaning_log.csv", index=False)

# ---------------------------------------------------------------- self-checks
assert df.index.is_unique and df.index.is_monotonic_increasing
assert df["pm25"].min() >= 0
assert len(df) == len(grid) and df["temp_c"].notna().all()
assert (daily.loc[daily["pm25"].notna(), "valid_hours"] >= 18).all()
print(f"\nhourly: {df.shape}, valid PM2.5 hours: {df['pm25'].notna().sum():,} "
      f"({df['pm25'].notna().mean():.0%}) | daily: {daily.shape}")
