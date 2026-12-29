# run.ps1 MODE WHO [kill]  -- throw-away windows-2025 runner: app\ is ready, linux-apps in dl\, WSL guest "lab" exists
param($Mode, $Who, $Kill = '')
$ErrorActionPreference = 'Stop'
function W([string]$path) { '/mnt/' + $path.Substring(0,1).ToLower() + $path.Substring(2).Replace('\','/') }
$root = (Get-Location).Path
New-Item -ItemType Directory -Force out, work | Out-Null
$win = (wsl.exe -d lab -u root -- sh -c "ip route show default | cut -d' ' -f3").Trim()
$me = (wsl.exe -d lab -u root -- sh -c "hostname -I | cut -d' ' -f1").Trim()
$python = (Get-Command python).Source
New-NetFirewallRule -DisplayName xos-in -Direction Inbound -Action Allow -Profile Any -Protocol TCP -LocalPort 7001,7002 | Out-Null
$i = 0
foreach ($exe in Get-ChildItem app -Recurse -Filter *.exe) {
    $i++
    New-NetFirewallRule -DisplayName "xos-block-$i" -Direction Outbound -Action Block -Program $exe.FullName `
        -RemoteAddress '0.0.0.0-126.255.255.255','128.0.0.0-255.255.255.255' | Out-Null
}
$agent = Start-Process $python -PassThru -NoNewWindow -RedirectStandardOutput out\agent.log -RedirectStandardError out\agent.err `
    -ArgumentList '-u','ci\pub\xos\agent.py','app','work','dl\apps\pb','C:\msys64\ucrt64\bin\gdb.exe',$win
$json = @{ who = $Who; win = $win; me = $me; kill = [bool]$Kill } | ConvertTo-Json -Compress
$json | Set-Content -Encoding ascii work\xos.json
wsl.exe -d lab -u root -- cp (W "$root\work\xos.json") /etc/xos.json
Start-Sleep 3
wsl.exe -d lab -u root -- bash (W "$root\ci\pub\xos\guest.sh") run (W $root) $Mode (W "$root\out")
$result = $LASTEXITCODE
Stop-Process -Id $agent.Id -Force -ErrorAction SilentlyContinue
exit $result
