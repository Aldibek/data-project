"""Step 1 - download the two RAW sources. Nothing is cleaned here.

Source A: OpenAQ public archive (AWS S3, no key needed) - hourly PM2.5 from the
          reference monitor in Almaty (location 8876, provider AirNow / US State Dept).
          One gzipped CSV per day -> we just glue them together as they are.
Source B: Open-Meteo Historical Weather API (ERA5 reanalysis) - hourly weather
          for the same coordinates. Saved exactly as the API returns it (JSON).
"""
import gzip
import io
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# one shared session that retries on network hiccups (1500+ small files)
http = requests.Session()
http.mount("https://", HTTPAdapter(max_retries=Retry(total=6, backoff_factor=1, status_forcelist=[500, 502, 503, 504])))

RAW = Path(__file__).parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

S3 = "https://openaq-data-archive.s3.amazonaws.com"
LOCATION_ID = 8876  # Almaty
YEARS = range(2020, 2026)
LAT, LON = 43.252855, 76.93118


def list_keys(year):
    """List every daily file of one year (S3 returns max 1000 keys per page)."""
    keys, token = [], None
    while True:
        params = {"list-type": 2, "prefix": f"records/csv.gz/locationid={LOCATION_ID}/year={year}/"}
        if token:
            params["continuation-token"] = token
        xml = http.get(S3, params=params, timeout=60).text
        keys += re.findall(r"<Key>([^<]+)</Key>", xml)
        m = re.search(r"<NextContinuationToken>([^<]+)<", xml)
        if not m:
            return keys
        token = m.group(1)


def fetch(key):
    r = http.get(f"{S3}/{key}", timeout=60)
    r.raise_for_status()
    df = pd.read_csv(io.BytesIO(gzip.decompress(r.content)), dtype=str)  # dtype=str: keep raw text
    df["source_file"] = key.split("/")[-1]
    return df


def download_pm25():
    keys = [k for y in YEARS for k in list_keys(y)]
    print(f"OpenAQ: {len(keys)} daily files")
    with ThreadPoolExecutor(8) as pool:
        frames = list(pool.map(fetch, keys))
    raw = pd.concat(frames, ignore_index=True)
    raw.to_csv(RAW / "openaq_almaty_pm25_raw.csv", index=False)
    print(f"OpenAQ: {len(raw):,} raw rows saved")


def download_weather():
    params = {
        "latitude": LAT, "longitude": LON,
        "start_date": f"{YEARS[0]}-01-01", "end_date": f"{YEARS[-1]}-12-31",
        "hourly": "temperature_2m,relative_humidity_2m,precipitation,snow_depth,"
                  "surface_pressure,wind_speed_10m,wind_direction_10m,boundary_layer_height",
        "timezone": "GMT",  # weather comes in UTC; PM2.5 comes in local time -> fixed in step 2
    }
    r = http.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=120)
    r.raise_for_status()
    (RAW / "openmeteo_almaty_weather_raw.json").write_text(r.text)
    print(f"Open-Meteo: {len(r.json()['hourly']['time']):,} hourly rows saved")


if __name__ == "__main__":
    download_pm25()
    download_weather()
