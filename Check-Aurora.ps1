# Run from Windows PowerShell after switching Aurora modes.
# Reads the current network state and uses only Codex's built-in network checks.
param([string]$Distro = "Ubuntu-24.04")

$ErrorActionPreference = 'Stop'
$app = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1
if (-not $app) { throw "The Windows OpenAI.Codex package was not found." }
$bin = Join-Path $app.InstallLocation "app\resources\codex.exe"
if (-not (Test-Path -LiteralPath $bin)) { throw "Bundled codex.exe was not found." }

function Get-AuroraRouteMode {
    $settings = Get-ItemProperty -LiteralPath "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    $tun = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -InterfaceAlias 'tun0' -ErrorAction SilentlyContinue
    $useLoopback = ($settings.ProxyEnable -eq 1 -and [string]$settings.ProxyServer -match '^(?:http://)?127\.0\.0\.1:29290/?$')
    $listeners = Get-NetTCPConnection -State Listen -LocalPort 29290 -ErrorAction SilentlyContinue
    $appIds = Get-Process -Name Aurora,aurora_slim -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id
    $ready = [bool]($listeners | Where-Object { $_.OwningProcess -in $appIds })
    if ($tun -and $useLoopback) { return 'both modes active' }
    if ($tun) { return 'TUN' }
    if ($useLoopback -and $ready) { return 'system proxy on 127.0.0.1:29290' }
    if ($useLoopback) { return 'system proxy waiting for Aurora port' }
    return 'no Aurora route detected'
}

$mode = Get-AuroraRouteMode
Write-Output ("Windows route: " + $mode)
Write-Output ("WSL distribution: " + $Distro)
& wsl.exe -d $Distro --exec ip -4 route show default
& wsl.exe -d $Distro --exec grep '^nameserver' /etc/resolv.conf
if ($mode -notin @('TUN', 'system proxy on 127.0.0.1:29290')) {
    Write-Warning "Wait for Aurora to finish switching, then run again. No external test was sent."
    return
}

Write-Output "Windows Codex (fresh process)"
& $bin features list | Select-String -Pattern '^respect_system_proxy\s' | ForEach-Object { $_.Line }
& $bin doctor --network-only --summary --no-color --ascii
$winStatus = $LASTEXITCODE
Write-Output "WSL Codex (fresh interactive Bash)"
& wsl.exe -d $Distro --cd '~' --exec /bin/bash -ic 'codex doctor --network-only --summary --no-color --ascii'
$linuxStatus = $LASTEXITCODE
Write-Output "Doctor exit codes: Windows=$winStatus WSL=$linuxStatus"
Write-Output "Check both the WebSocket and HTTP rows. A warning can occur even with exit code 0."
if ((Get-AuroraRouteMode) -ne $mode) { Write-Warning "Aurora changed modes during the test." }
