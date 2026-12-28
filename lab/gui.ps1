param([string]$App)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class Window {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr hWnd, out Rect rect);
    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr hWnd);
}
'@

$env:QT_QUICK_BACKEND = 'software'
$gui = Start-Process -FilePath "$App\neroshop.exe" -WorkingDirectory $env:RUNNER_TEMP -PassThru
$deadline = (Get-Date).AddSeconds(100)
do {
    Start-Sleep -Seconds 2
    $gui.Refresh()
    if ($gui.HasExited) { throw "GUI exited early with $($gui.ExitCode)" }
    if ((Get-Date) -gt $deadline) { throw 'No window with an active IPC connection' }
    $ipc = Get-NetTCPConnection -OwningProcess $gui.Id -RemotePort 50880 -State Established -ErrorAction SilentlyContinue
} until ($gui.MainWindowHandle -and $ipc)
Get-Process neroshop,neroshopd,tor -ErrorAction Stop | Format-Table Name,Id,Path
[Window]::SetForegroundWindow($gui.MainWindowHandle) | Out-Null
Start-Sleep -Seconds 3
$rect = [Window+Rect]::new()
if (![Window]::GetWindowRect($gui.MainWindowHandle, [ref]$rect)) { throw 'No GUI bounds' }
$bitmap = [Drawing.Bitmap]::new(($rect.Right - $rect.Left), ($rect.Bottom - $rect.Top))
$graphics = [Drawing.Graphics]::FromImage($bitmap)
try {
    $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bitmap.Size)
    $bitmap.Save("$PWD\neroshop.png", [Drawing.Imaging.ImageFormat]::Png)
    $colors = [Collections.Generic.HashSet[int]]::new()
    for ($x = 0; $x -lt $bitmap.Width; $x += 16) {
        for ($y = 0; $y -lt $bitmap.Height; $y += 16) {
            [void]$colors.Add($bitmap.GetPixel($x, $y).ToArgb())
        }
    }
    if ($colors.Count -lt 3) { throw 'Blank screenshot' }
} finally {
    $graphics.Dispose()
    $bitmap.Dispose()
}
if (!$gui.CloseMainWindow() -or !$gui.WaitForExit(30000) -or $gui.ExitCode -ne 0) {
    throw 'The GUI did not close normally'
}
