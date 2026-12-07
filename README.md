# Earthquakes around Almaty: from two raw catalogues to a data story

CSS 330 Data Wrangling and Visualization, final project.

**Audience:** the Almaty city emergency department (people who decide where to run building checks and drills).

**Questions**
1. Is the region becoming more seismically active, or are we only recording more earthquakes?
2. Do two international catalogues agree about the same earthquake?
3. Which cities have the most strong earthquakes nearby?
4. Can a model forecast where the next magnitude 4.7+ earthquake is likely? (advanced part)

## Data sources and licences

| Source | What | Access | Licence |
|---|---|---|---|
| USGS ComCat | 3,018 events, 1970 to 1 Dec 2026, 500 km around Almaty | https://earthquake.usgs.gov/fdsnws/event/1/ | US Government work, public domain; cite USGS |
| EMSC | 5,361 events, 2004 to 1 Dec 2026, 4.5 degree circle | https://www.seismicportal.eu/fdsnws/event/1/ | Open access; cite EMSC (check the current terms on seismicportal.eu before publishing) |
| GeoNames cities5000 | 70,200 world cities with population | https://download.geonames.org/export/dump/ | CC BY 4.0 |

No personal data is collected. All three are official download services, no scraping.

## How to run

```
pip install -r requirements.txt
./run_all.sh
```

| Step | Script | Output |
|---|---|---|
| 1 | `src/01_download.py` | `data/raw/` (three raw files, untouched) |
| 2 | `src/02_clean.py` | `data/clean/catalog_clean.csv`, `cities_clean.csv`, `cleaning_log.md` |
| 3 | `src/03_analysis.py` | `figures/01-05`, tables and `analysis_summary.json` in `data/clean/` |
| 4 | `src/04_model.py` | `figures/06`, `data/clean/model_metrics.json`, `tableau/forecast_2026_12.csv` |
| 5 | `src/05_build_tableau.py` | `tableau/earthquakes.csv`, `tableau/almaty_earthquakes.twb` |

The download step asks the services for data up to 1 Dec 2026, so results are reproducible; the agencies can still revise old events.

## Dashboard

Open `tableau/almaty_earthquakes.twb` in Tableau Desktop / Public 2026.3+. Keep the CSV files in the same folder.
Two dashboards: **Seismic record** (KPIs, three filters, map, two trend charts, city ranking, catalogue agreement)
and **Forecast** (probability map for December 2026, top cells, model quality).

## What was wrong with the raw data

See `data/clean/cleaning_log.md` for exact counts. Main problems: missing and zero magnitudes in USGS, different column
names, time formats and separators, different study areas, mixed magnitude scales (mb, Mw, Ms, ML), default depth values
written instead of measurements (73% of EMSC and 64% of USGS depths), impossible depths, and the same earthquake listed
in both catalogues with different time, place and magnitude.

## Limits

- Earthquakes cannot be predicted. The model gives a monthly probability per 1x1 degree cell and mostly captures aftershock clustering.
- Magnitudes of different scales are not converted to one scale.
- Exposure uses city points from GeoNames, not building-level data.
