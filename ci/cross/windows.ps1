param([Parameter(Mandatory)][ValidatePattern('^(windows-2022|native|sync-close)$')][string]$Case)
$ErrorActionPreference = 'Stop'
# Only the controller in WSL receives this value, over stdin. Never pass it
# to a child environment, command line, shared folder or PowerShell output.
$seed = [string]$env:STAGENET_SEED_1
Remove-Item Env:STAGENET_SEED_1 -ErrorAction SilentlyContinue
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
    if ($Case -eq 'sync-close') {
        $env:CROSS_RPC_PINS = python -B ci/cross/rpc.py --resolve
        if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve approved stagenet nodes' }
        $script = (Resolve-Path ci/cross/syncclose.py).Path
    }
    if ($Case -eq 'native') {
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
        $env:CROSS_RPC_PINS = python -B ci/cross/rpc.py --resolve
        if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve approved stagenet nodes' }
    }
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ((Get-Service MpsSvc).Status -ne 'Running' -or $profiles.Count -ne 3 -or
        @($profiles | Where-Object Enabled -ne 'True').Count) {
        throw 'Windows firewall must be enabled for every profile'
    }
    foreach ($program in $targets) {
        foreach ($direction in 'Inbound','Outbound') {
            New-NetFirewallRule -DisplayName "$group-$direction-$program" -Group $group `
                -Action Block -Profile Any -Direction $direction -Program $program -Enabled True | Out-Null
        }
    }
    # Clients delegate lookups to the system DNS service. Blocking that service also
    # cuts the runner off from Actions in a long job, so only its names still resolve.
    $servers = @(Get-DnsClientServerAddress -AddressFamily IPv4 |
        ForEach-Object ServerAddresses | Select-Object -Unique)
    foreach ($suffix in '.github.com','.githubusercontent.com','.githubapp.com','.windows.net','.azure.com') {
        Add-DnsClientNrptRule -Namespace $suffix -NameServers $servers -Comment $group
    }
    Add-DnsClientNrptRule -Namespace '.' -NameServers '127.0.0.1' -Comment $group
    Clear-DnsClientCache
    if (Resolve-DnsName example.com -DnsOnly -ErrorAction SilentlyContinue) { throw 'Names still resolve' }
    if (-not (Resolve-DnsName github.com -DnsOnly -ErrorAction SilentlyContinue)) { throw 'Actions names do not resolve' }
    $rules = @(Get-NetFirewallRule -PolicyStore ActiveStore -Group $group)
    if ($rules.Count -ne 6 -or @($rules | Where-Object {
        $_.Enabled -ne 'True' -or $_.Action -ne 'Block'
    }).Count) { throw 'Missing active firewall rules' }
    foreach ($program in $targets) {
        foreach ($direction in 'Inbound','Outbound') {
            $filters = @($rules | Where-Object Direction -eq $direction |
                Get-NetFirewallApplicationFilter | Where-Object Program -eq $program)
            if ($filters.Count -ne 1) { throw 'Missing executable firewall filter' }
        }
    }
    $env:CROSS_FIREWALL = 'active'
    if ($created) {
        $start = [Diagnostics.ProcessStartInfo]::new('wsl.exe')
        $start.UseShellExecute = $false
        $start.RedirectStandardInput = $true
        $start.StandardInputEncoding = [Text.UTF8Encoding]::new($false)
        foreach ($arg in $arguments) { $start.ArgumentList.Add($arg) }
        $guest = [Diagnostics.Process]::Start($start)
        try {
            $guest.StandardInput.WriteLine(($seed.Trim() -replace '\s+', ' '))
        } finally {
            $guest.StandardInput.Close()
            $seed = $null
        }
    }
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
    Get-DnsClientNrptRule | Where-Object Comment -eq $group | Remove-DnsClientNrptRule -Force
    Clear-DnsClientCache # Lookups that failed while blocked would break the evidence upload
    if ($result -ne 0) {
        Set-Content -Path (Join-Path $evidence "$Case-failure.txt") -Value 'Check initialization and runner logs'
    }
}
exit $result
