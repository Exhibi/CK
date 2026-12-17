@echo off
chcp 65001 >nul
cd /d %~dp0
py -m pip install --upgrade pyinstaller
py -m PyInstaller --noconfirm --clean --windowed --onefile --name WarehouseManagement main.py
pause
