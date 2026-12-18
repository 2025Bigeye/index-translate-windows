@echo off
rem 打开数据/配置目录 %LOCALAPPDATA%\IndexTranslate
chcp 65001 >nul
if not exist "%LOCALAPPDATA%\IndexTranslate" mkdir "%LOCALAPPDATA%\IndexTranslate"
start "" explorer.exe "%LOCALAPPDATA%\IndexTranslate"
