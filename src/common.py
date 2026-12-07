"""Shared constants and helpers."""
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW, CLEAN, FIG, TAB = ROOT / "data/raw", ROOT / "data/clean", ROOT / "figures", ROOT / "tableau"
for p in (CLEAN, FIG, TAB):
    p.mkdir(parents=True, exist_ok=True)

ALMATY = (43.24, 76.95)      # study centre
RADIUS_KM = 500              # study area


def haversine(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (works on numpy arrays)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))

# Smallest magnitude USGS records completely in this region for the whole period
# (maximum-curvature estimate from 03_analysis.py: 4.6-4.7). Used for trends and the model.
M_COMPLETE = 4.7
