#!/bin/sh
# Runs the whole project from raw download to Tableau workbook.
set -e
cd "$(dirname "$0")/src"
python3 01_download.py
python3 02_clean.py
python3 03_analysis.py
python3 04_model.py
python3 05_build_tableau.py
