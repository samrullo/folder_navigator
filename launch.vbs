' Start Project Launcher with pythonw (no console window).
' First run calls install.bat when the virtualenv is missing.

Option Explicit

Dim fso, shell, root, pythonw

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root
pythonw = root & "\.venv\Scripts\pythonw.exe"

If Not fso.FileExists(pythonw) Then
    shell.Run "cmd /c """ & root & "\install.bat""", 1, True
End If

If fso.FileExists(pythonw) Then
    shell.Run """" & pythonw & """ -m folder_navigator", 0, False
Else
    MsgBox "Could not find " & pythonw & vbCrLf & vbCrLf & "Run install.bat, then try again.", vbCritical, "Project Launcher"
End If
