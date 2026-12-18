@echo off
rem 命令行翻译接入器 - 用法: translate "要翻译的文本" [-t en|ja|ko|...]
rem 不带参数双击运行会进入交互式翻译。
chcp 65001 >nul
set "ROOT=%~dp0.."
"%ROOT%\runtime\python\python.exe" "%ROOT%\tools\translate_cli.py" %*
