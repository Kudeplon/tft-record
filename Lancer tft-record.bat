@echo off
title tft-record
cd /d "%~dp0"
echo Verification des modules...
python -m pip install --quiet --disable-pip-version-check -r requirements.txt
start "" pythonw app.py
