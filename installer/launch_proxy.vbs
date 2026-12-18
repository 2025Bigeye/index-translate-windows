' launch_proxy.vbs - silently start the local Index-Translate proxy.
' Installed at {app}\bin\launch_proxy.vbs; the project root is its parent.
Option Explicit
Dim fso, shell, here, root, pyw, script, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)

' Also support running straight from a checkout where the script sits in installer\.
If Not fso.FileExists(root & "\runtime\python\pythonw.exe") Then
  If fso.FileExists(fso.GetParentFolderName(root) & "\runtime\python\pythonw.exe") Then
    root = fso.GetParentFolderName(root)
  End If
End If

pyw = root & "\runtime\python\pythonw.exe"
script = root & "\app\proxy_nogui.py"

If Not fso.FileExists(pyw) Then
  MsgBox "未找到内置 Python 运行时：" & vbCrLf & pyw, vbCritical, "Index-Translate"
  WScript.Quit 1
End If
If Not fso.FileExists(script) Then
  MsgBox "未找到代理脚本：" & vbCrLf & script, vbCritical, "Index-Translate"
  WScript.Quit 1
End If

cmd = """" & pyw & """ """ & script & """"
' 0 = hidden window, False = do not wait for the proxy to exit.
shell.Run cmd, 0, False
