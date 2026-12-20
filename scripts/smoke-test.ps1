param(
    [string]$BaseUrl = "http://localhost:8000",
    [string]$Email = "admin@autojob.local",
    [string]$Password = "ChangeMe123!"
)

$ErrorActionPreference = "Stop"

function Get-Json([string]$Path, [hashtable]$Headers = @{}) {
    return Invoke-RestMethod -Uri "$BaseUrl$Path" -Method Get -Headers $Headers
}

$health = Get-Json "/health"
if ($health.status -ne "ok") {
    throw "API health check failed: $($health | ConvertTo-Json -Compress)"
}

$ready = Get-Json "/ready"
if ($ready.status -ne "ready") {
    throw "API readiness check failed: $($ready | ConvertTo-Json -Compress)"
}

$body = @{ email = $Email; password = $Password } | ConvertTo-Json
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$login = Invoke-RestMethod -Uri "$BaseUrl/api/v1/auth/login" -Method Post -Body $body -ContentType "application/json" -WebSession $session
$headers = @{ Authorization = "Bearer $($login.access_token)" }
$me = Get-Json "/api/v1/auth/me" $headers

$dashboard = Get-Json "/api/v1/dashboard" $headers
$jobs = Get-Json "/api/v1/jobs?limit=5" $headers
$sources = Get-Json "/api/v1/sources" $headers
$providers = Get-Json "/api/v1/jobs/providers" $headers

Write-Host "Health:        $($health.status) (db: $($health.database))"
Write-Host "Ready:         $($ready.status)"
Write-Host "User:          $($me.email)"
Write-Host "Imported jobs: $($dashboard.imported_jobs)"
Write-Host "Candidates:    $($dashboard.candidates)"
Write-Host "Applications:  $($dashboard.application_targets) ($($dashboard.submitted_applications) submitted)"
Write-Host "Jobs page:     $(@($jobs.items).Count) item(s) of $($jobs.total)"
Write-Host "Sources:       $(@($sources).Count) connected"
Write-Host "Providers:     $(@($providers).Count) available"
Write-Host "Smoke test completed."
