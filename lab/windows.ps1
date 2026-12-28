param([ValidateSet('gui','peers','restart','kill','break','console')][string]$Case)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Requires a disposable hosted VM' }
$zip = Resolve-Path 'package/neroshop-windows-x86_64.zip'
$expected = ((Get-Content "$zip.sha256" -Raw) -split '\s+')[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) { throw 'ZIP checksum mismatch' }
$destination = "$env:RUNNER_TEMP\é 测试"
Expand-Archive -LiteralPath $zip -DestinationPath $destination
$app = "$destination\neroshop"
$python = (Get-Command python.exe).Source

# A stock hosted image may have MSYS2 preinstalled. Keep only Windows on the app search path.
$env:Path = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
foreach ($root in @("$env:SystemDrive\msys64", "$env:SystemDrive\msys32")) {
    if (Test-Path $root) {
        Remove-Item -LiteralPath $root -Recurse -Force
        if (Test-Path $root) { throw "Could not remove $root" }
    }
}
if (Get-Command pacman.exe,msys2.exe -ErrorAction SilentlyContinue) {
    throw 'MSYS2 still present'
}
if (Get-ChildItem $app -Recurse -Filter msys-2.0.dll) { throw 'MSYS2 runtime in zip' }

# Block all three programs before the first launch, including profile creation.
Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True
if (Get-NetFirewallProfile -PolicyStore ActiveStore | Where-Object Enabled -NE True) {
    throw 'Windows Firewall is disabled'
}
foreach ($file in @('neroshop.exe', 'neroshopd.exe', 'tor\tor.exe')) {
    $exe = (Resolve-Path "$app\$file").Path
    $rule = New-NetFirewallRule -DisplayName "Offline $file" -Program $exe -Profile Any -Direction Outbound -Action Block
    $active = Get-NetFirewallRule -PolicyStore ActiveStore -Name $rule.Name -ErrorAction Stop
    if (!$active -or $active.Enabled -ne 'True' -or $active.Action -ne 'Block') { throw "No outbound block for $file" }
}
if (Test-Path "$env:LOCALAPPDATA\neroshop") { throw 'Expected a clean profile' }
if (Get-Process neroshop,neroshopd,tor -ErrorAction SilentlyContinue) { throw 'Unexpected existing process' }
if ($Case -eq 'gui') {
    & "$PSScriptRoot\gui.ps1" $app
} elseif ($Case -eq 'peers') {
    $env:ROUNDS = '3'
    & $python "$PSScriptRoot\peer.py" "$app\neroshopd.exe"
    if ($LASTEXITCODE) { throw 'Peer checks failed' }
} else {
    & $python "$PSScriptRoot\tor.py" $app $Case
    if ($LASTEXITCODE) { throw 'Tor checks failed' }
}
$deadline = (Get-Date).AddSeconds(90)
while ($left = Get-Process neroshop,neroshopd,tor -ErrorAction SilentlyContinue) {
    if ((Get-Date) -gt $deadline) { throw "Processes still running: $left" }
    Start-Sleep 1
}
Write-Host 'PASS no GUI, daemon or Tor left running'
