# Stops and removes the dashboard: the scheduled task here, then the service and files on the Pi.
# Keeps this folder, your config and /opt/eink. Usage: .\remove.ps1 [-Config FILE]
param([string]$Config = $(if ($env:EINK_CONFIG) { $env:EINK_CONFIG } else { Join-Path $PSScriptRoot 'config.json' }))
$ErrorActionPreference = 'Stop'
$file = Get-Item -LiteralPath $Config
$pi = (Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8 | ConvertFrom-Json).pi
$sshArgs = @()
if ($pi.key_file) {
    $key = $pi.key_file -replace '^~', $env:USERPROFILE
    if (-not [IO.Path]::IsPathRooted($key)) { $key = Join-Path $file.DirectoryName $key }
    $sshArgs = @('-i', $key, '-o', 'IdentitiesOnly=yes')
}
Unregister-ScheduledTask -TaskName 'Pi e-ink dashboard' -Confirm:$false -ErrorAction SilentlyContinue
$ErrorActionPreference = 'Continue'
ssh @sshArgs $pi.host "systemctl disable --now eink-dashboard; rm -f /etc/systemd/system/eink-dashboard.service; rm -rf /opt/eink-dashboard; systemctl daemon-reload"
if ($LASTEXITCODE -eq 0) { Write-Host 'Removed. The screen keeps its last picture until something else draws on it.' } else { Write-Host 'The task is gone, but the Pi could not be cleaned. Run this again when it is on.' }
