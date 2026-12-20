@echo off
chcp 65001 >nul
title Klockmick
python -I "%~dp0pc\klockmick.py" %*
if errorlevel 1 pause
