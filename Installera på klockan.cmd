@echo off
chcp 65001 >nul
title Installera Klockmick
python -E "%~dp0pc\klockmick.py" installera
pause
