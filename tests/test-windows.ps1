# Offline script-level tests. All Windows state below is local to this test.
$ErrorActionPreference = 'Stop'
$checker = Join-Path (Split-Path -Parent $PSScriptRoot) 'Check-Aurora.ps1'
$fixture = @{
    Settings = [pscustomobject]@{ ProxyEnable = 0; ProxyServer = '127.0.0.1:29290' }
    Adapter = 'Ethernet'
    Address = '127.0.0.1'
    Port = 29290
    Owner = 'Aurora'
}

function Get-ItemProperty {
    param($LiteralPath)
    return $fixture.Settings
}
function Get-NetRoute {
    param($AddressFamily, $DestinationPrefix)
    if ($AddressFamily -ne 'IPv4' -or $DestinationPrefix -ne '0.0.0.0/0') { throw 'Unexpected route query' }
    [pscustomobject]@{ InterfaceAlias = $fixture.Adapter }
}
function Get-NetTCPConnection {
    param($State, $LocalPort)
    if ($State -ne 'Listen') { throw 'Unexpected TCP state' }
    if ($LocalPort -eq $fixture.Port) {
        [pscustomobject]@{ LocalAddress = $fixture.Address; OwningProcess = 42 }
    }
}
function Get-Process {
    param($Id)
    if ($Id -ne 42) { throw 'Unexpected listener ID' }
    [pscustomobject]@{ ProcessName = $fixture.Owner }
}
function Get-AppxPackage { throw 'Mode checks must work without Codex' }
function wsl.exe { throw 'Mode checks must work without WSL' }

function Assert-Mode {
    param([string]$Expected, [hashtable]$Options = @{})
    $actual = @(& $checker -ModeOnly @Options)
    if ($actual.Count -ne 1 -or $actual[0] -cne $Expected) {
        throw "Expected $Expected but received [$actual]"
    }
    Write-Output "ok $Expected"
}

Assert-Mode unknown
$fixture.Adapter = 'tun0'
Assert-Mode tun
$fixture.Settings.ProxyEnable = 1
Assert-Mode conflict
$fixture.Adapter = 'Ethernet'
Assert-Mode proxy
$fixture.Settings.ProxyServer = 'http://127.0.0.1:29290/'
$fixture.Owner = 'aurora_slim'
Assert-Mode proxy
$fixture.Address = '192.0.2.1'
Assert-Mode waiting
$fixture.Address = '127.0.0.1'
$fixture.Owner = 'AnotherClient'
Assert-Mode waiting
# No call to Windows Codex or WSL even in full mode if detection is inconclusive.
& $checker -WarningAction SilentlyContinue | Out-Null

$custom = @{ TunAlias = 'OtherTun'; ProxyPort = 7890; ProxyProcessName = @('Other', 'AnotherClient') }
$fixture.Settings.ProxyServer = '127.0.0.1:7890'
Assert-Mode unknown
Assert-Mode waiting $custom
$fixture.Port = 7890
Assert-Mode proxy $custom
$fixture.Settings.ProxyServer = '127.0.0.1:78900'
Assert-Mode unknown $custom
$fixture.Adapter = 'OtherTun'
Assert-Mode conflict $custom
$fixture.Settings.ProxyEnable = 0
Assert-Mode tun $custom
Assert-Mode unknown
Write-Output 'Windows mode tests passed.'
