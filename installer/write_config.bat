@echo off
rem 接入器：把沉浸式翻译连接配置写入数据目录 immersive-translate.json
chcp 65001 >nul
set "ROOT=%~dp0.."
"%ROOT%\runtime\python\python.exe" "%ROOT%\tools\first_run.py" config
if errorlevel 1 pause
