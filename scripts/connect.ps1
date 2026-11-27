# Windows PowerShell 5.1+ with OpenSSH. Private keys stay on your own computer.
param(
    [Parameter(Mandatory=$true)][string]$Frontend,
    [Parameter(Mandatory=$true)][string]$Endpoint,
    [string]$KeyPath = "",
    [int]$LocalPort = 8787
)
$ErrorActionPreference = "Stop"
if ($Frontend -notmatch '^[a-zA-Z0-9_-]+@[a-zA-Z0-9.-]+$' -or $Endpoint -notmatch '^/[a-zA-Z0-9_./-]+$') { throw "Invalid frontend or endpoint" }
if ($LocalPort -lt 1024 -or $LocalPort -gt 65535) { throw "Invalid local port" }
Get-Command ssh -ErrorAction Stop | Out-Null
$identity = @()
if ($KeyPath) { $identity = @('-i', $KeyPath, '-o', 'IdentitiesOnly=yes') }
$raw = & ssh @identity $Frontend "cat -- '$Endpoint'"
if ($LASTEXITCODE -ne 0) { throw "Cannot read connection file. Check your frontend access and job readiness." }
$c = ($raw -join "`n") | ConvertFrom-Json
if ($c.host -notmatch '^[a-zA-Z0-9.-]+$' -or $c.service_user -notmatch '^[a-zA-Z0-9_-]+$') { throw "Invalid endpoint identity" }
foreach ($port in @($c.http_port,$c.ssh_port)) { if ($port -notmatch '^\d+$' -or [int]$port -lt 1024 -or [int]$port -gt 65535) { throw "Invalid endpoint port" } }
# Match connect.sh: scope trust to frontend/project/service owner, not a
# recycled compute-node hostname. Ordinary frontend SSH checking is unchanged.
$aliasInput = $Frontend + "`n" + $Endpoint + "`n" + $c.service_user
$hasher = [Security.Cryptography.SHA256]::Create()
try {
    $aliasHash = ($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($aliasInput)) | ForEach-Object { $_.ToString('x2') }) -join ''
} finally { $hasher.Dispose() }
$hostAlias = 'signcorra-' + $aliasHash
Write-Host "Private SSH identity: $hostAlias (service owner $($c.service_user))"
Write-Host "Verify the private server fingerprint: $($c.host_key_fingerprint)"
Write-Host "Connecting... Complete any SSH prompts. Waiting for the app readiness check."
# Run the bounded probe only after authentication. It must be asynchronous:
# LocalCommand itself is synchronous, while HTTP needs SSH's forwarding loop.
# UTF-16 encoding avoids nested quoting and supports Windows PowerShell 5.1.
$probe = @'
$url = 'http://127.0.0.1:__PORT__/'
$deadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $deadline) {
    try {
        $result = Invoke-RestMethod -Uri ($url + 'readyz') -TimeoutSec 1 -ErrorAction Stop
        if ($result.ready -eq $true) {
            Write-Host ("Connected. Open " + $url + " in your browser. Keep this window open.") -ForegroundColor Green
            exit 0
        }
    } catch { }
    Start-Sleep -Milliseconds 250
}
Write-Host ("SSH connected, but the app readiness check timed out. Check the server job and try " + $url) -ForegroundColor Yellow
'@
$probe = $probe.Replace('__PORT__', [string]$LocalPort)
$encodedProbe = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($probe))
$localCommand = "cmd.exe /c start /b powershell.exe -NoProfile -EncodedCommand $encodedProbe"
& ssh @identity -N -T -J $Frontend -p $c.ssh_port -o "HostKeyAlias=$hostAlias" -o PermitLocalCommand=yes -o "LocalCommand=$localCommand" -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L "127.0.0.1:${LocalPort}:127.0.0.1:$($c.http_port)" "$($c.service_user)@$($c.host)"
if ($LASTEXITCODE -ne 0) { throw "SSH tunnel exited with code $LASTEXITCODE" }
