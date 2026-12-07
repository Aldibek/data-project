"""Step 1 - download the three raw sources into data/raw/ (no cleaning here).

Sources
  USGS ComCat   https://earthquake.usgs.gov/fdsnws/event/1/   (US public domain)
  EMSC          https://www.seismicportal.eu/fdsnws/event/1/  (cite EMSC)
  GeoNames      https://download.geonames.org/export/dump/    (CC BY 4.0)
Study area: 500 km (about 4.5 degrees) around Almaty (43.24 N, 76.95 E).
"""
from pathlib import Path
from urllib.request import urlopen, Request

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)
LAT, LON, END = 43.24, 76.95, "2026-12-01"

SOURCES = {
    "usgs_almaty_500km_raw.csv": (
        "https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv"
        f"&starttime=1970-01-01&endtime={END}&latitude={LAT}&longitude={LON}"
        "&maxradiuskm=500&orderby=time-asc"),
    "emsc_almaty_4.5deg_raw.txt": (
        "https://www.seismicportal.eu/fdsnws/event/1/query?format=text"
        f"&start=1998-01-01&end={END}&lat={LAT}&lon={LON}"
        "&maxradius=4.5&limit=20000&orderby=time-asc"),
    "geonames_cities5000.zip":
        "https://download.geonames.org/export/dump/cities5000.zip",
}

for name, url in SOURCES.items():
    target = RAW / name
    if target.exists():
        print(f"skip  {name} (already downloaded)")
        continue
    req = Request(url, headers={"User-Agent": "css330-final-project"})
    with urlopen(req, timeout=120) as resp:
        target.write_bytes(resp.read())
    print(f"saved {name}  {target.stat().st_size:,} bytes")
