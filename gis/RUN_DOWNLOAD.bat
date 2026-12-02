@echo off
REM GC-9: download the free Margalla Hills data layers into gis\raw\
cd /d "%~dp0"
echo Downloading DEM, WorldCover, OpenStreetMap and Open-Meteo data (about 300 MB)...
python download_data.py
echo.
echo Finished. You can close this window.
