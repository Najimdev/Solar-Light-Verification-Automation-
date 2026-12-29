' Premium Project: starts the app with no black window and opens it in the browser.
'
' Double-click this file once, in the shared OneDrive folder: start.bat (launch.py) makes this laptop's own copy of the
' app and puts a "Premium Project" icon on the desktop and in the Start menu. From then on that icon is all you need.
' The icon points at %LOCALAPPDATA%\SolarLampVerification\start, so it keeps working when the shared folder is moved.
' When the app is already running, the icon just opens it in the browser.
' The first start on a laptop (installing the Python packages) shows the window, so the progress is visible.
' What start.bat shows is kept in %LOCALAPPDATA%\SolarLampVerification\logs\start.log.
' To see everything it does, use "Premium Project (troubleshoot)" in the Start menu: start.bat in a window.
Option Explicit
Dim sh, fso, here, root, logs, q, port, i, onlyShortcuts, appDir

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
q = Chr(34)
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\SolarLampVerification"
logs = root & "\logs"
port = sh.ExpandEnvironmentStrings("%SOLAR_PORT%")
If port = "%SOLAR_PORT%" Or port = "" Then port = "5057"

onlyShortcuts = False
For i = 0 To WScript.Arguments.Count - 1
  If LCase(WScript.Arguments(i)) = "/shortcuts" Then onlyShortcuts = True
Next

' The folder whose version is started: this one, or from the desktop icon the shared folder noted by launch.py.
appDir = here
If LCase(here) = LCase(root & "\start") Then
  appDir = Trim(Replace(Replace(ReadPath(root & "\shared.txt"), vbCr, ""), vbLf, ""))
  If appDir = "" Then appDir = here
  If Not fso.FileExists(appDir & "\VERSION") Then appDir = here
  On Error Resume Next
  MakeShortcuts
  On Error GoTo 0
End If
If onlyShortcuts Then WScript.Quit 0

' Already running on this laptop, and the same version: open it in the browser, nothing else.
' (A copy left running from before an update is replaced: start.bat closes it and starts the new one.)
If Running() And RunningVersion() = ThisVersion() Then
  sh.Run "http://127.0.0.1:" & port & "/"
  WScript.Quit 0
End If

If Not fso.FolderExists(root) Then fso.CreateFolder root
If Not fso.FolderExists(logs) Then fso.CreateFolder logs

' As in the card app: the browser opens at once on a "Starting Premium Project..." page from this laptop's disk,
' which opens the app by itself as soon as it answers, so nobody clicks again thinking nothing happened.
' The app then doesn't open a tab of its own. start.bat writes status.js next to it while it installs.
Dim loading, st, own
loading = here & "\static\premium\loading.html"
On Error Resume Next
If Not fso.FolderExists(root & "\loading") Then fso.CreateFolder root & "\loading"
If Not fso.FolderExists(root & "\loading\brand") Then fso.CreateFolder root & "\loading\brand"
If fso.FileExists(loading) Then
  fso.CopyFile loading, root & "\loading\loading.html", True
  fso.CopyFile here & "\static\brand\logo.png", root & "\loading\brand\logo.png", True
  Set st = fso.CreateTextFile(root & "\loading\status.js", True)
  st.WriteLine "window.PPSTATUS=null;"
  st.Close
  Set st = fso.CreateTextFile(root & "\loading\port.js", True)
  st.WriteLine "window.PPPORT=" & port & ";window.PPVERSION=" & q & ThisVersion() & q & ";"
  st.Close
  If Err.Number = 0 Then
    sh.Run q & root & "\loading\loading.html" & q
    If Err.Number = 0 Then sh.Environment("Process")("SOLAR_NO_BROWSER") = "1"
  End If
End If
Err.Clear
On Error GoTo 0

'' Another version is still running. The new one is made ready first, beside it: only when it opens is the running one closed.
' When the shared folder's version is not complete yet, the running one stays and the start page opens it.
If Running() Then
  sh.Run "cmd /c " & q & q & here & "\start.bat" & q & " --quiet --check > " & q & logs & "\check.log" & q & " 2>&1" & q, 0, True
  own = Trim(Replace(Replace(ReadText(root & "\current.txt"), vbCr, ""), vbLf, ""))
  If own = "" Then                        ' nothing is ready yet (the first update from 1.9): the version that runs stays open
    sh.Run "http://127.0.0.1:" & port & "/"
    WScript.Quit 0
  End If
  If RunningBuild() = own Then WScript.Quit 0
  StopOld
End If

If Ready() Then
  ' everything is installed: start without a window (the app opens the browser itself)
  sh.Run "cmd /c " & q & q & here & "\start.bat" & q & " --quiet > " & q & logs & "\start.log" & q & " 2>&1" & q, 0, False
Else
  ' first start on this laptop, or new packages to install: show the window so the progress is visible
  sh.Run q & here & "\start.bat" & q, 1, False
End If
WScript.Quit 0


Function Running()
  Dim http
  Running = False
  On Error Resume Next
  Set http = CreateObject("WinHttp.WinHttpRequest.5.1")
  http.SetTimeouts 1500, 1500, 1500, 3000
  http.Open "GET", "http://127.0.0.1:" & port & "/health", False
  http.Send
  If Err.Number = 0 Then
    If http.Status = 200 Then Running = True
  End If
  Err.Clear
End Function

Function RunningVersion()
  RunningVersion = RunningPart("version")
End Function

Function RunningBuild()
  RunningBuild = RunningPart("build")
End Function

Function RunningPart(name)
  Dim http, m
  RunningPart = ""
  On Error Resume Next
  Set http = CreateObject("WinHttp.WinHttpRequest.5.1")
  http.SetTimeouts 1500, 1500, 1500, 3000
  http.Open "GET", "http://127.0.0.1:" & port & "/health", False
  http.Send
  If Err.Number = 0 Then
    m = InStr(http.ResponseText, """" & name & """")
    If m > 0 Then
      m = Mid(http.ResponseText, m + Len(name) + 2)
      m = Mid(m, InStr(m, """") + 1)
      RunningPart = Split(m, """")(0)
    End If
  End If
  Err.Clear
End Function

Sub StopOld()
  ' asks the running copy to stop (copies from 1.2 on have /api/quit), then waits up to 15 seconds
  Dim http, n
  On Error Resume Next
  Set http = CreateObject("WinHttp.WinHttpRequest.5.1")
  http.SetTimeouts 1500, 1500, 1500, 3000
  http.Open "POST", "http://127.0.0.1:" & port & "/api/quit", False
  http.Send ""
  Err.Clear
  For n = 1 To 30
    WScript.Sleep 500
    If Not Running() Then Exit For
  Next
  Err.Clear
End Sub

Function ThisVersion()
  ThisVersion = Trim(Replace(Replace(ReadText(appDir & "\VERSION"), vbCr, ""), vbLf, ""))
End Function

Function ReadText(p)
  ReadText = ""
  On Error Resume Next
  If fso.FileExists(p) Then
    If fso.GetFile(p).Size > 0 Then ReadText = fso.OpenTextFile(p, 1).ReadAll
  End If
  Err.Clear
End Function

Function ReadPath(p)
  ' shared.txt is written in the encoding this script reads as Unicode, so a folder name may hold any letters
  ReadPath = ""
  On Error Resume Next
  If fso.FileExists(p) Then ReadPath = fso.OpenTextFile(p, 1, False, -1).ReadAll
  Err.Clear
End Function

Function Ready()
  Dim inst
  Ready = False
  If Not fso.FileExists(root & "\venv\Scripts\python.exe") Then Exit Function
  inst = ReadText(root & "\venv\installed.txt")
  If appDir = here And LCase(here) = LCase(root & "\start") Then Ready = True   ' no shared folder now: the laptop's own copy starts as it is
  If inst <> "" And inst = ReadText(appDir & "\requirements.txt") Then Ready = True
End Function

Sub MakeShortcuts()
  Dim icon, wsExe
  icon = here & "\static\brand\app.ico"
  wsExe = sh.ExpandEnvironmentStrings("%SystemRoot%") & "\System32\wscript.exe"
  Shortcut sh.SpecialFolders("Desktop") & "\Premium Project.lnk", wsExe, q & WScript.ScriptFullName & q, icon, _
           "Start Premium Project and open it in the browser"
  Shortcut sh.SpecialFolders("Programs") & "\Premium Project.lnk", wsExe, q & WScript.ScriptFullName & q, icon, _
           "Start Premium Project and open it in the browser"
  Shortcut sh.SpecialFolders("Programs") & "\Premium Project (troubleshoot).lnk", here & "\start.bat", "", icon, _
           "Start Premium Project in a window that shows everything it does"
End Sub

Sub Shortcut(path, target, args, icon, desc)
  Dim s
  Set s = sh.CreateShortcut(path)
  If fso.FileExists(path) Then
    If LCase(s.TargetPath) = LCase(target) And s.Arguments = args And LCase(s.IconLocation) = LCase(icon & ",0") Then Exit Sub
  End If
  s.TargetPath = target
  s.Arguments = args
  s.WorkingDirectory = here
  s.IconLocation = icon & ",0"
  s.Description = desc
  s.Save
End Sub
