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
    if (!$client.HasExited) {
        $client.CloseMainWindow() | Out-Null
        if (!$client.WaitForExit(20000)) { Note "${label}: client did not close within 20 s"; Stop-Process -Id $client.Id -Force }
    }
    Start-Sleep 15
    $left = Get-Process neroshopd, tor -ErrorAction SilentlyContinue
    Note "${label}: processes left after closing the client: $(($left.ProcessName -join ', '))"
    $left | Stop-Process -Force
    Start-Sleep 3
    return [bool]$result
}

if (!(Start-Client 'default')) {
    # CI machines have no GPU. Record whether Qt's software renderer works.
    $env:QT_QUICK_BACKEND = 'software'
    if (!(Start-Client 'software')) { $failures += 'the client did not start' }
    else { Note 'NOTE: no usable OpenGL here, the client only started with QT_QUICK_BACKEND=software' }
}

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
