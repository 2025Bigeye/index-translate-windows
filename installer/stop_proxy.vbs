' stop_proxy.vbs - stop the background Index-Translate proxy (hidden console).
Option Explicit
Dim fso, shell, here, root, py, tool
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
If Not fso.FileExists(root & "\runtime\python\python.exe") Then
  root = fso.GetParentFolderName(root)
End If
py = root & "\runtime\python\python.exe"
tool = root & "\tools\itproxy.py"
shell.Run """" & py & """ """ & tool & """ stop", 0, True
