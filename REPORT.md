# Almaty smog: when, why, and can we see it coming?

*CSS 330 final project report. Team: ______ . Audience: Almaty akimat (environment department) and city residents.*

## 1. Question and why this data

Every winter Almaty residents see the grey layer over the city, but the discussion usually stops at "the air is bad". We wanted three concrete answers:

1. **When** exactly is the air dangerous (season, hour)?
2. **Why** - is it traffic, heating, or the weather?
3. **Can a smog day be predicted a day ahead** from an ordinary weather forecast, so the city can warn people?

We combined two raw open sources by hour: PM2.5 measurements from the Almaty reference monitor (OpenAQ archive, 1,555 daily files, Apr 2020 - Nov 2025) and hourly ERA5 weather from the Open-Meteo API for the same coordinates. PM2.5 is the pollutant with the strongest proven health effect, and the WHO guideline (15 µg/m³ daily mean) gives a clear yardstick.

## 2. Wrangling: what was wrong and what we did

The PM2.5 files were not analysis-ready. Main problems (full log: `outputs/cleaning_log.csv`):

- **Mixed time zones.** Timestamps switch from `+06:00` to `+05:00` in March 2024, when Kazakhstan moved to one time zone. Treated as plain text, half the data would be shifted by an hour and would not match the weather. We converted everything to UTC, joined with weather on UTC, then derived local time.
- **Impossible values.** 57 negative concentrations (instrument noise near zero) -> removed.
- **Sensor glitches.** 3 isolated one-hour spikes (e.g. 12 -> 248 -> 16 µg/m³ on a July afternoon) -> removed. Rule: over 100 µg/m³ above both neighbours and 3x larger. The rule deliberately keeps New Year's night (301 µg/m³ at 02:00 on 1 Jan 2025), because neighbouring hours are high too - that is real pollution from fireworks.
- **Missing data.** 14,570 hours (29%) are simply absent; the monitor was offline for months in 2021-2022. We built the full hourly grid to make gaps visible, interpolated only gaps of 1-2 hours (655 values, flagged), and left long gaps empty.
- **Biased daily means.** PM2.5 has a strong daily cycle, so a "daily mean" from a few hours is misleading. A day counts only with at least 18 of 24 valid hours; 631 days were excluded, 1,416 remain.
- **Weather.** Nested JSON flattened, wind converted from km/h to m/s, 6-month gap in boundary-layer height (Jan-Jun 2024) left empty.

New features: season, heating season (15 Oct - 15 Apr), hour, weekday/weekend, AQI category (US EPA breakpoints), WHO exceedance flag.

## 3. Analysis and findings

**Summary statistics.** Daily PM2.5: mean 28.4, median 16.3, max 229 µg/m³, skewness 2.5. The distribution has a long right tail, so we report medians and use rank-based tests. 53% of valid days exceed the WHO guideline; 23% exceed 35 µg/m³.

**Finding 1 - it is a winter problem (group-by).**

| Season | Mean | Median | Days above WHO limit |
|---|---|---|---|
| Winter | 65.3 | 59.1 | 96.5% |
| Spring | 17.1 | 14.1 | 44.1% |
| Summer | 10.7 | 10.3 | 7.9% |
| Autumn | 25.0 | 18.6 | 68.1% |

Winter air is about 6 times dirtier than summer air. In summer Almaty is close to clean.

**Finding 2 - worst in the afternoon, not at night (pivot table hour x month).** In January the mean is ~40 µg/m³ at 07:00 and ~98 µg/m³ at 15:00. This is the opposite of a typical traffic pattern. The monitor is in the upper part of the city; a likely explanation is that daytime upslope air carries the polluted layer from the lower city up, and clean mountain air drains down at night. *What this does not show:* it is one monitor - the lower city probably has a different daily profile.

**Finding 3 - heating, not traffic (statistical tests).** Heating-season days have a median of 32.1 vs 11.2 µg/m³ outside it (2.9x). Mann-Whitney p < 0.001; a random heating day is dirtier than a random non-heating day 91% of the time. Inside the heating season, weekdays (median 30.8) and weekends (37.1) do not differ (Mann-Whitney p = 0.27). If commuter traffic were the main source, weekends would be cleaner - they are not.

**Finding 4 - the "lid" matters more than the wind (correlations).** Spearman correlation with daily PM2.5 inside the heating season (to remove the trivial "winter is cold and dirty" effect):

| Weather variable | All days | Heating season only |
|---|---|---|
| Mixing (boundary-layer) height | -0.77 | -0.65 |
| Temperature | -0.73 | -0.58 |
| Precipitation | -0.17 | -0.47 |
| Wind speed | -0.15 | -0.05 |

Heating-season days with a shallow mixing layer (below the median) average 67 µg/m³; with a deep layer, 25 µg/m³. Of shallow-layer days 77% exceed 35 µg/m³ versus 16% of deep-layer days (chi-square = 216, p < 0.001). Surprisingly, surface wind speed explains almost nothing - Almaty sits in a basin where wind is weak anyway; what matters is how high the pollution can rise.

**Limits.** Correlation is not causation: mixing height and temperature are themselves related. Neighbouring days are not independent (smog episodes last several days), so true p-values are larger than printed; we rely on effect sizes. Weather is reanalysis for a ~10 km grid cell, not a station measurement.

## 4. Advanced part: predicting smog from weather

**Why this method.** The practical question is a forecast, so we trained regression models to predict a day's mean PM2.5 from that day's weather (which a weather forecast provides a day ahead). Target: log(1 + PM2.5), because of the skew. **Split by time**, not randomly: trained on 1,053 days up to 13 Nov 2024, tested on the last 12 months (363 days). A random split would leak, because neighbouring days look alike.

| Model | MAE, µg/m³ | R² | Smog days (>35) caught | False alarms |
|---|---|---|---|---|
| Baseline: monthly average | 11.6 | 0.42 | 86% | 38% |
| Baseline: same as yesterday | 10.1 | 0.56 | 70% | 31% |
| **Linear regression, weather only** | 11.3 | **0.56** | **89%** | 28% |
| Gradient boosting, weather + calendar | 12.5 | 0.21 | 85% | 27% |
| Gradient boosting + yesterday's PM2.5 | 10.2 | 0.48 | 86% | 23% |

**What we learned.**

- The simple linear model is the best choice: it matches "same as yesterday" on R² without needing any measurement, and catches 89% of smog days versus 70%.
- The more complex model did **not** help. Gradient boosting learned the level of the dirtier winters of 2021-2023 and over-predicted the cleaner 2024-25 winter (R² 0.21). With ~1,000 training days and a changing pollution level, more flexibility means more over-fitting. We report this honestly rather than hiding it.
- Coefficients (per one standard deviation): temperature -45%, humidity -17%, mixing height -15%, pressure -13%, precipitation -10% in PM2.5. They agree with the correlation analysis.
- **Validity checks.** Errors grow on dirty days (mean under-prediction of ~10-15 µg/m³ for days in the 35-75 range), so the model is better at saying "tomorrow is a smog day" than at giving the exact number. 28% of its smog alerts are false alarms. Winter means differ a lot between years (110 µg/m³ in winter 2021 vs 50-58 in 2024-25), partly because early winters have few valid days - a year-to-year trend cannot be claimed from this data.

## 5. Dashboard

`tableau/almaty_air_dashboard.twb` - one interactive dashboard with Year and Season filters applied to all views: four KPIs, monthly trend, hour x month heatmap, share of hours by AQI category, mixing height vs PM2.5 (one dot per day), and model prediction vs reality.

## 6. Recommendations for the akimat

1. **Issue next-day smog warnings.** A weather forecast alone flags about 9 of 10 smog days. Trigger: forecast cold day with low mixing height during the heating season.
2. **Target heating emissions first** (coal-fired heat plants and private-house stoves). The weekday/weekend result says traffic restrictions alone will not fix winter smog.
3. **Advice for residents.** In winter, ventilate and exercise outdoors in the early morning rather than the afternoon (upper city); on warning days, sensitive groups should stay indoors.
4. **Fix the measurement gap.** 29% of hours are missing and the city is represented here by a single monitor. A denser, reliable public network is needed to verify these patterns in the lower city.

## Sources

- OpenAQ data archive, location 8876 (provider: AirNow). CC BY 4.0. https://docs.openaq.org
- Open-Meteo Historical Weather API (ERA5, Copernicus Climate Change Service). CC BY 4.0. https://open-meteo.com
- WHO global air quality guidelines 2021 (PM2.5 24-hour guideline 15 µg/m³).
