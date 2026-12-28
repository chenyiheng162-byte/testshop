param([Parameter(Mandatory)][ValidatePattern('^(windows-2022|native-(linux|windows)(-direct|-arbitration)?)$')][string]$Case)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path lab).Path
$script = (Resolve-Path ci/cross/run.py).Path
$env:CROSS_DOCS = [Environment]::GetFolderPath('MyDocuments')
$env:PYTHONDONTWRITEBYTECODE = '1'
$work = Join-Path $root 'work'
$evidence = Join-Path $root 'evidence'
New-Item -ItemType Directory -Path $work,(Join-Path $root 'bus') | Out-Null
$bundle = Join-Path $work 'unpacked\neroshop'
$targets = @('neroshop.exe','neroshopd.exe','tor\tor.exe') | ForEach-Object { Join-Path $bundle $_ }
$group = 'Beta-' + [guid]::NewGuid().ToString('N')
$created = $false
$guest = $null
$result = 1
try {
    if ($Case -ne 'windows-2022') {
        # No WSL1 fallback: the fixed IPC and SOCKS ports would collide.
        if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
            throw 'WSL is not provisioned'
        }
        $archive = Join-Path $root 'guest\guest.tar'
        New-Item -ItemType Directory -Path (Join-Path $root 'guest-root') | Out-Null
        wsl.exe --import $group (Join-Path $root 'guest-root') $archive --version 2
        if ($LASTEXITCODE -ne 0) { throw 'Cannot provision a WSL2 guest on this runner' }
        $created = $true
        if (-not ($root -match '^([A-Za-z]):\\([a-zA-Z0-9._\\-]+)$')) { throw 'Unsupported mount path' }
        $mount = '/mnt/' + $Matches[1].ToLower() + '/' + $Matches[2].Replace('\','/')
        $arguments = @('-d',$group,'-u','root','--exec','unshare','--net','--',
            'bash','/opt/check/wsl.sh',$Case,$mount)
        $guest = Start-Process wsl.exe -ArgumentList $arguments -NoNewWindow -PassThru
    }
    # Price sites can fail at once (refuse), stall in name lookup (dns) or lose packets (drop).
    $net = if ($env:CROSS_NET) { $env:CROSS_NET } else { 'dns' }
    if ($net -notin 'dns','refuse','drop') { throw 'Unknown CROSS_NET' }
    if ($net -ne 'dns') {
        $names = 'api.coingecko.com','api.coinmarketcap.com','api.cryptorank.io','api.kraken.com',
            'billboard.service.cryptowat.ch','cdn.jsdelivr.net','coincodex.com','haveno.markets',
            'ticker-api.cointelegraph.com'
        # A documentation address: blocked by the firewall, or unanswered on the network.
        Add-Content "$env:SystemRoot\System32\drivers\etc\hosts" ($names | ForEach-Object { "203.0.113.1 $_" })
    }
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ((Get-Service MpsSvc).Status -ne 'Running' -or $profiles.Count -ne 3 -or
        @($profiles | Where-Object Enabled -ne 'True').Count) {
        throw 'Windows firewall must be enabled for every profile'
    }
    foreach ($program in $targets) {
        foreach ($direction in 'Inbound','Outbound') {
            if ($net -eq 'drop' -and $direction -eq 'Outbound' -and $program -eq $targets[0]) { continue }
            New-NetFirewallRule -DisplayName "$group-$direction-$program" -Group $group `
                -Action Block -Profile Any -Direction $direction -Program $program -Enabled True | Out-Null
        }
    }
    # Prevent resolver requests delegated by the client to the system DNS service.
    New-NetFirewallRule -DisplayName "$group-DNS" -Group $group -Action Block -Profile Any `
        -Direction Outbound -Service Dnscache -Enabled True | Out-Null
    $rules = @(Get-NetFirewallRule -PolicyStore ActiveStore -Group $group)
    if ($rules.Count -ne $(if ($net -eq 'drop') { 6 } else { 7 }) -or @($rules | Where-Object {
        $_.Enabled -ne 'True' -or $_.Action -ne 'Block'
    }).Count) { throw 'Missing active firewall rules' }
    foreach ($program in $targets) {
        foreach ($direction in 'Inbound','Outbound') {
            $filters = @($rules | Where-Object Direction -eq $direction |
                Get-NetFirewallApplicationFilter | Where-Object Program -eq $program)
            if ($net -eq 'drop' -and $direction -eq 'Outbound' -and $program -eq $targets[0]) { continue }
            if ($filters.Count -ne 1) { throw 'Missing executable firewall filter' }
        }
    }
    $env:CROSS_FIREWALL = 'active'
    Push-Location $work
    try {
        python $script $Case windows $root
        $result = $LASTEXITCODE
    } finally { Pop-Location }
    if ($guest -and (-not $guest.WaitForExit(120000) -or $guest.ExitCode -ne 0)) { $result = 1 }
} finally {
    # Leave the executable blocks in place until this disposable VM is destroyed.
    if ($created) { wsl.exe --unregister $group }
    foreach ($process in Get-Process -Name neroshop,neroshopd,tor -ErrorAction SilentlyContinue) {
        if ($targets -contains $process.Path) { Stop-Process -Id $process.Id -Force }
    }
    Get-NetFirewallRule -DisplayName "$group-DNS" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    if ($result -ne 0) {
        Set-Content -Path (Join-Path $evidence "$Case-failure.txt") -Value 'Check initialization and runner logs'
    }
}
exit $result
