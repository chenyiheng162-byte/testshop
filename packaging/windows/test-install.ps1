# Install silently on a clean Windows machine, start the client, take screenshots
# and uninstall. Outbound traffic of the installed programs is blocked first, so
# the test node does not join the real network. Run from an elevated prompt.
param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path
$dir = Join-Path $env:LOCALAPPDATA 'Programs\neroshop'
$failures = @()
function Note($text) { Write-Host $text; Add-Content "$Out\result.txt" $text }
Add-Type -Namespace Win32 -Name User -MemberDefinition @'
[DllImport("user32.dll", CharSet = CharSet.Unicode)]
public static extern int GetClassName(System.IntPtr window, System.Text.StringBuilder name, int size);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr window);
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint x, uint y, uint data, System.UIntPtr extra);
[DllImport("user32.dll")] public static extern bool MoveWindow(System.IntPtr window, int x, int y, int width, int height, bool repaint);
[DllImport("user32.dll")] public static extern bool ClientToScreen(System.IntPtr window, ref Point point);
[StructLayout(LayoutKind.Sequential)] public struct Point { public int X; public int Y; }
'@
function Window-Class($handle) {
    $name = New-Object System.Text.StringBuilder 256
    [Win32.User]::GetClassName($handle, $name, 256) | Out-Null
    $name.ToString()
}
function Screenshot($name) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save("$Out\$name.png"); $g.Dispose(); $bmp.Dispose()
}

if (Test-Path $dir) { throw "Unexpected existing install" }
$p = Start-Process $Setup -ArgumentList '/S' -Wait -PassThru
if ($p.ExitCode) { throw "Installer exit code $($p.ExitCode)" }
Note ("installer: {0:N1} MB" -f ((Get-Item $Setup).Length / 1MB))
Note ("installed: {0:N1} MB" -f ((Get-ChildItem $dir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))
if (!(Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\neroshop.lnk")) { $failures += 'no Start menu shortcut' }

foreach ($exe in Get-ChildItem $dir -Recurse -Filter *.exe) {
    New-NetFirewallRule -DisplayName "neroshop-test $($exe.Name)" -Direction Outbound -Program $exe.FullName -Action Block | Out-Null
}
# Only Windows itself on PATH, as on a machine without MSYS2 or Qt.
$env:PATH = "$env:SystemRoot\system32;$env:SystemRoot"

# Positions are inside the window, the same as in the Linux install test.
function Click($window, $x, $y) {
    $p = New-Object Win32.User+Point; $p.X = $x; $p.Y = $y
    [Win32.User]::ClientToScreen($window, [ref]$p) | Out-Null
    [Win32.User]::SetCursorPos($p.X, $p.Y) | Out-Null
    Start-Sleep -Milliseconds 300
    [Win32.User]::mouse_event(2, 0, 0, 0, [System.UIntPtr]::Zero)
    Start-Sleep -Milliseconds 100
    [Win32.User]::mouse_event(4, 0, 0, 0, [System.UIntPtr]::Zero)
}
# A throwaway wallet and account. Outbound traffic is blocked.
function Register-Account($window) {
    Add-Type -AssemblyName System.Windows.Forms
    [Win32.User]::SetForegroundWindow($window) | Out-Null
    Click $window 511 536; Start-Sleep 5
    Screenshot 'register-page'
    foreach ($y in 244, 304) {
        Click $window 500 $y
        [System.Windows.Forms.SendKeys]::SendWait('test-only')
    }
    Click $window 576 440; Start-Sleep 20
    Screenshot 'keys-page'
    Click $window 973 340; Start-Sleep 5
    Screenshot 'account-page'
    Click $window 511 478; Start-Sleep 25
    Screenshot 'home-page'
    $key = Get-ChildItem $env:USERPROFILE -Recurse -Force -Filter *.key -ErrorAction SilentlyContinue |
        Where-Object FullName -like '*neroshop*keys*' | Select-Object -First 1
    Note "registration: account key created=$([bool]$key)"
    return [bool]$key
}

function Start-Client($label) {
    # Start through the shortcut's working directory, as the Start menu would.
    $client = Start-Process "$dir\neroshop.exe" -WorkingDirectory $dir -PassThru `
        -RedirectStandardOutput "$Out\client-$label.log" -RedirectStandardError "$Out\client-$label.err.log"
    Start-Sleep 45
    $client.Refresh()
    $daemon = Get-Process neroshopd -ErrorAction SilentlyContinue
    $tor = Get-Process tor -ErrorAction SilentlyContinue
    $ipc = [bool](Get-NetTCPConnection -LocalPort 50880 -ErrorAction SilentlyContinue)
    $class = if ($client.HasExited) { '' } else { Window-Class $client.MainWindowHandle }
    Note "${label}: client running=$(!$client.HasExited) window='$($client.MainWindowTitle)' class=$class neroshopd=$([bool]$daemon) tor=$([bool]$tor) port50880=$ipc"
    Screenshot "first-page-$label"
    # An error box also carries the program's name. Only a Qt window means the interface came up.
    $result = !$client.HasExited -and $class -like 'Qt5*' -and $daemon -and $ipc
    if ($result) {
        if (!(Register-Account $client.MainWindowHandle)) { $script:failures += 'no account keys, registration did not happen' }
        $client.Refresh()
        if ($client.HasExited) { $script:failures += 'the client exited while registering' }
    }
    if (!$client.HasExited) {
        $client.CloseMainWindow() | Out-Null
        if (!$client.WaitForExit(20000)) { Note "${label}: client did not close within 20 s"; Stop-Process -Id $client.Id -Force }
    }
    Start-Sleep 15
    $left = Get-Process neroshopd, tor -ErrorAction SilentlyContinue
    # They stay running on purpose here: the upgrade and the uninstall below have to cope.
    Note "${label}: processes left after closing the client: $(($left.ProcessName -join ', '))"
    return [bool]$result
}

# No environment variables: the client has to cope with a machine without OpenGL by itself.
if (!(Start-Client 'default')) { $failures += 'the client did not start' }

function Installed-Processes { @(Get-Process neroshop, neroshopd, tor -ErrorAction SilentlyContinue | Where-Object Path -like "$dir\*") }

# Install over the running programs, as an upgrade would.
Note "before the upgrade: $((Installed-Processes).ProcessName -join ', ')"
$p = Start-Process $Setup -ArgumentList '/S' -Wait -PassThru
Note "upgrade: exit code $($p.ExitCode), still running: $((Installed-Processes).ProcessName -join ', ')"
if ($p.ExitCode -or (Installed-Processes).Count) { $failures += 'upgrade over the running programs failed' }

# Uninstall while the daemon and tor run.
Start-Process "$dir\neroshopd.exe" -WorkingDirectory $dir
Start-Sleep 20
Note "before the uninstall: $((Installed-Processes).ProcessName -join ', ')"
if (!(Installed-Processes).Count) { $failures += 'neroshopd did not start after the upgrade' }
Set-Content "$dir\untouched.txt" 'User file'
$p = Start-Process "$dir\Uninstall.exe" -ArgumentList '/S' -Wait -PassThru
Start-Sleep 10
$rest = @(Get-ChildItem $dir -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object FullName)
Note "uninstall: exit code $($p.ExitCode), left in the install folder: $($rest -join ', ')"
if ($rest.Count -ne 1 -or $rest[0] -ne "$dir\untouched.txt") { $failures += 'uninstall did not leave exactly the user file' }
if (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\neroshop.lnk") { $failures += 'shortcut left behind' }
if (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\neroshop') { $failures += 'uninstall registry key left behind' }
if ($failures) { Note "FAILED: $($failures -join '; ')"; exit 1 }
Note 'all checks passed'
