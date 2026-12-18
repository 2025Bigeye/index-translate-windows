' translator_ui.vbs - launch the tkinter connector GUI without a console window.
Option Explicit
Dim fso, shell, here, root, pyw, script
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
If Not fso.FileExists(root & "\runtime\python\pythonw.exe") Then
  root = fso.GetParentFolderName(root)
End If
pyw = root & "\runtime\python\pythonw.exe"
script = root & "\tools\translator_ui.py"
shell.Run """" & pyw & """ """ & script & """", 0, False
