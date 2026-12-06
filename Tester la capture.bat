@echo off
title tft-record - test de capture
cd /d "%~dp0"
python -m pip install --quiet --disable-pip-version-check -r requirements.txt
python enregistreur.py --test
pause
