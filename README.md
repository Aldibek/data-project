# Almaty smog: when, why, and can we see it coming?

CSS 330 final project - from raw data to data story.

**Audience:** Almaty city administration (akimat) and residents who plan outdoor activity.
**Question:** When is Almaty's air dangerous, what drives it, and can smog days be predicted a day ahead from the weather forecast?

## Data sources (both raw, combined by hour)

| Source | What | Access | Licence |
|---|---|---|---|
| [OpenAQ data archive](https://docs.openaq.org/aws/about), location 8876 "Almaty" | Hourly PM2.5 from the reference monitor (provider AirNow / US State Dept), Apr 2020 - Nov 2025, 1,555 daily `csv.gz` files | Public AWS S3 bucket `openaq-data-archive`, no key | OpenAQ CC BY 4.0; AirNow data is US-government public domain |
| [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) | Hourly ERA5 reanalysis weather at the monitor's coordinates (temperature, humidity, pressure, wind, precipitation, snow, boundary-layer height) | Public API, no key | CC BY 4.0 (Open-Meteo), Copernicus ERA5 licence |

No personal data. No scraping - both are official open-data endpoints.

## How to run

```bash
pip install -r requirements.txt
python 01_download.py                 # raw data -> data/raw/        (~3 min, needs internet)
python 02_clean.py                    # cleaning -> data/clean/ + outputs/cleaning_log.csv
python 03_analysis.py                 # statistics, tests, figures -> outputs/
python 04_model.py                    # advanced part: prediction models -> outputs/
python 05_export_tableau.py           # flat CSV for Tableau -> tableau/
python 06_build_tableau_workbook.py   # writes tableau/almaty_air_dashboard.twb
```

Then open `tableau/almaty_air_dashboard.twb` in Tableau Desktop.
The workbook stores the absolute path of the CSV; if you move the folder, rerun step 6 (or point Tableau to the CSV when it asks).

## What was wrong with the raw data (full counts in `outputs/cleaning_log.csv`)

| Problem | Rows | What we did |
|---|---|---|
| Everything is text; 7 of 10 columns are constants | 34,534 | cast types, dropped constants |
| Timestamps mix `+06:00` and `+05:00` (Kazakhstan changed time zone in March 2024) | 34,534 | converted to UTC, then to `Asia/Almaty` local time |
| Negative concentrations (down to -3) | 57 | set to NaN - physically impossible |
| One-hour spikes (e.g. 12 -> 248 -> 16 in July) | 3 | set to NaN - sensor glitch; New Year fireworks kept |
| Hours simply missing from the files (monitor offline for months in 2021-22) | 14,570 | full hourly grid built so gaps are visible |
| Gaps of 1-2 hours | 655 | linear interpolation, flagged in `pm25_interpolated` |
| Gaps over 2 hours | 13,975 | left empty - not invented |
| Weather arrives as nested JSON, UTC, wind in km/h | 52,608 | flattened, joined on UTC hour, wind -> m/s |
| Boundary-layer height missing Jan-Jun 2024 (API gap) | 4,368 | left empty |
| Days with under 18 valid hours | 631 | daily mean not computed (75% completeness rule) |

Result: 35,129 valid hours (72%), 1,416 valid days.

## Files

- `data/raw/` - untouched downloads; `data/clean/` - `almaty_hourly.csv`, `almaty_daily.csv`
- `outputs/analysis_results.txt` - every number quoted in the report; `outputs/figures/` - 4 charts
- `outputs/model_metrics.csv`, `linear_coefficients.csv`, `feature_importance.csv`, `predictions_daily.csv`
- `tableau/almaty_air_dashboard.twb` + `almaty_air_tableau.csv` - interactive dashboard
- `REPORT.md` - the short report
