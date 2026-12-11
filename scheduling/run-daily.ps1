# Daily Job Scout run, started by Task Scheduler (scheduling/job-scout-daily.xml).
# Makes sure Docker Desktop is up, runs one Scrape Run plus backup in the repo
# folder, and exits with the scraper's exit code so a failed run shows as a
# non-zero "Last Run Result" in Task Scheduler's history.

# No ErrorActionPreference = 'Stop': in PowerShell 5.1 it turns docker's stderr into errors.
Set-Location (Split-Path -Parent $PSScriptRoot)

function Test-DockerEngine {
    docker info *> $null
    return $LASTEXITCODE -eq 0
}

if (-not (Test-DockerEngine)) {
    $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    Write-Output "Starting Docker Desktop: $dockerDesktop"
    Start-Process $dockerDesktop
    $deadline = (Get-Date).AddMinutes(5)
    while (-not (Test-DockerEngine)) {
        if ((Get-Date) -gt $deadline) {
            Write-Error 'Docker engine did not start within 5 minutes.' -ErrorAction Continue
            exit 2
        }
        Start-Sleep -Seconds 5
    }
}

docker compose run --rm scraper --keyword developer
$exitCode = $LASTEXITCODE
Write-Output "Scraper exited with $exitCode"
exit $exitCode
