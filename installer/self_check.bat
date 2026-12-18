@echo off
rem 自检：打印服务状态并做一次真实翻译测试
chcp 65001 >nul
set "ROOT=%~dp0.."
"%ROOT%\runtime\python\python.exe" "%ROOT%\tools\itproxy.py" status
"%ROOT%\runtime\python\python.exe" "%ROOT%\tools\first_run.py" check
if errorlevel 1 (
  echo 服务未就绪，尝试启动...
  "%ROOT%\runtime\python\python.exe" "%ROOT%\tools\itproxy.py" start
)
"%ROOT%\runtime\python\python.exe" "%ROOT%\tools\itproxy.py" test
pause
