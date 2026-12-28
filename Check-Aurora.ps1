# Read-only Windows diagnostics. Use -ModeOnly without WSL or Codex.
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()][string]$Distro = 'Ubuntu-24.04',
    [ValidateRange(1, 65535)][int]$ProxyPort = 29290,
    [ValidateNotNullOrEmpty()][string]$TunAlias = 'tun0',
    [ValidateNotNullOrEmpty()][string[]]$ProxyProcessName = @('Aurora', 'aurora_slim'),
    [switch]$ModeOnly
)

$ErrorActionPreference = 'Stop'

function Get-AuroraRouteMode {
    $settings = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
    $tun = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
        Where-Object { $_.InterfaceAlias -eq $TunAlias }
    $enabled = $settings.ProxyEnable -eq 1
    $server = ([string]$settings.ProxyServer).Trim()
    $expected = '^(?:http://)?127\.0\.0\.1:' + $ProxyPort + '/?$'
    if ($tun -and $enabled) { return 'conflict' }
    if ($tun) { return 'tun' }
    if (-not $enabled -or $server -notmatch $expected) { return 'unknown' }

    $listeners = Get-NetTCPConnection -State Listen -LocalPort $ProxyPort -ErrorAction SilentlyContinue
    foreach ($listener in $listeners) {
        if ($listener.LocalAddress -notin @('127.0.0.1', '0.0.0.0')) { continue }
        $process = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        if ($process -and $process.ProcessName -in $ProxyProcessName) { return 'proxy' }
    }
    return 'waiting'
}

$mode = Get-AuroraRouteMode
if ($ModeOnly) { return $mode }
Write-Output ("Windows route: " + $mode)
if ($mode -notin @('tun', 'proxy')) {
    Write-Warning "Check the proxy settings, port owner and TUN route. No external test was sent."
    return
}

$app = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1
if (-not $app) { throw "The Windows OpenAI.Codex package was not found." }
$bin = Join-Path $app.InstallLocation "app\resources\codex.exe"
if (-not (Test-Path -LiteralPath $bin)) { throw "Bundled codex.exe was not found." }

Write-Output ("WSL distribution: " + $Distro)
& wsl.exe -d $Distro --exec ip -4 route show default
& wsl.exe -d $Distro --exec grep '^nameserver' /etc/resolv.conf

Write-Output "Windows Codex (fresh process)"
& $bin features list | Select-String -Pattern '^respect_system_proxy\s' | ForEach-Object { $_.Line }
& $bin doctor --network-only --summary --no-color --ascii
$winStatus = $LASTEXITCODE
Write-Output "WSL Codex (fresh interactive Bash)"
& wsl.exe -d $Distro --cd '~' --exec /bin/bash -ic 'codex doctor --network-only --summary --no-color --ascii'
$linuxStatus = $LASTEXITCODE
Write-Output "Doctor exit codes: Windows=$winStatus WSL=$linuxStatus"
Write-Output "Check both the WebSocket and HTTP rows. A warning can occur even with exit code 0."
if ((Get-AuroraRouteMode) -ne $mode) { Write-Warning "Windows routes changed during the test." }
