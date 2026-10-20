[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$Port = 18087,

    [double]$SoakDurationSeconds = 600.0,

    [switch]$LifecycleOnly,

    [string]$ServerModule = 'app.main:app',

    [double]$HealthTimeoutSeconds = 45.0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot 'Backend'
$frontendRoot = Join-Path $repoRoot 'Frontend'
$resultsRoot = Join-Path $backendRoot 'results'
$npmCache = Join-Path $repoRoot '.npm-cache'
$server = $null
$previousPythonUtf8 = $env:PYTHONUTF8
$previousPythonUnbuffered = $env:PYTHONUNBUFFERED
Import-Module (Join-Path $PSScriptRoot 'Stage6Gate.ProcessGuard.psm1') -Force

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,

        [Parameter(Mandatory = $true)]
        [string[]]$ArgumentList,

        [Parameter(Mandatory = $true)]
        [string]$WorkingDirectory,

        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    Write-Host "[GATE] $Label"
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            throw "$Label failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

function Resolve-ProjectPython {
    param(
        [switch]$AllowSystemFallback
    )

    $candidates = @(
        (Join-Path $repoRoot '.venv\python.exe'),
        (Join-Path $repoRoot '.venv\Scripts\python.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    if ($AllowSystemFallback) {
        foreach ($commandName in @('python.exe', 'python')) {
            $command = Get-Command $commandName -ErrorAction SilentlyContinue
            if ($null -ne $command -and $command.Source) {
                Write-Warning "No project .venv found; lifecycle-only mode will use system Python at $($command.Source)."
                return $command.Source
            }
        }
    }

    throw 'No project Python found. Install Backend/requirements-py311-dev-lock.txt into .venv first.'
}

function Assert-ExactDevelopmentLock {
    param([string]$PythonPath)

    Write-Host '[GATE] exact Python 3.11 development lock'
    $freeze = & $PythonPath -m pip freeze
    if ($LASTEXITCODE -ne 0) {
        throw "pip freeze failed with exit code $LASTEXITCODE"
    }
    $lockPath = Join-Path $backendRoot 'requirements-py311-dev-lock.txt'
    $lock = Get-Content -LiteralPath $lockPath |
        Where-Object { $_ -and -not $_.StartsWith('#') }
    $difference = Compare-Object -ReferenceObject ($lock | Sort-Object) -DifferenceObject ($freeze | Sort-Object)
    if ($difference) {
        $difference | Format-Table -AutoSize
        throw 'The active environment differs from requirements-py311-dev-lock.txt.'
    }
}

function Wait-ForHealth {
    param(
        [System.Diagnostics.Process]$Process,
        [int]$HealthPort,
        [double]$TimeoutSeconds
    )

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    do {
        Start-Sleep -Milliseconds 500
        if ($Process.HasExited) {
            throw "Uvicorn exited during startup with code $($Process.ExitCode)."
        }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$HealthPort/api/tuning/health" -TimeoutSec 2
            if ($health.status -eq 'ok' -and $health.version) {
                return
            }
        }
        catch {
            # Startup races are expected until the deadline; the server log is
            # preserved and printed by the caller if the deadline expires.
        }
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Uvicorn health check did not become ready within $TimeoutSeconds seconds."
}

if (
    [double]::IsNaN($SoakDurationSeconds) -or
    [double]::IsInfinity($SoakDurationSeconds) -or
    $SoakDurationSeconds -le 0
) {
    throw 'SoakDurationSeconds must be finite and positive.'
}
if (
    [double]::IsNaN($HealthTimeoutSeconds) -or
    [double]::IsInfinity($HealthTimeoutSeconds) -or
    $HealthTimeoutSeconds -le 0
) {
    throw 'HealthTimeoutSeconds must be finite and positive.'
}
if ([string]::IsNullOrWhiteSpace($ServerModule)) {
    throw 'ServerModule must not be empty.'
}

$python = if ($LifecycleOnly) {
    Resolve-ProjectPython -AllowSystemFallback
}
else {
    Resolve-ProjectPython
}
$pythonVersion = (& $python -c 'import platform; print(platform.python_version())').Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Unable to query the active project Python version: $python."
}
if (-not $pythonVersion.StartsWith('3.11.')) {
    if ($LifecycleOnly) {
        Write-Warning "Lifecycle-only mode is using Python $pythonVersion; the full Stage 6 gate still requires Python 3.11.x."
    }
    else {
        throw "Stage 6 requires Python 3.11.x; active project Python is $pythonVersion."
    }
}
$durationArgument = $SoakDurationSeconds.ToString(
    '0.###',
    [Globalization.CultureInfo]::InvariantCulture
)
$portArgument = $Port.ToString([Globalization.CultureInfo]::InvariantCulture)
$primaryFailure = $null
$serverCreationTimeUtcTicks = $null

try {
    Write-Host "[GATE] repo=$repoRoot"
    Write-Host "[GATE] python=$pythonVersion ($python)"
    if (-not $LifecycleOnly) {
        $npm = (Get-Command npm.cmd -ErrorAction Stop).Source
        Write-Host "[GATE] node=$(& node --version) npm=$(& $npm --version)"
    }
    else {
        Write-Warning 'Lifecycle-only mode skips dependency, backend, and frontend gates; it is for automated process-guard regression only.'
    }
    if ($SoakDurationSeconds -lt 600) {
        Write-Warning 'Quick duration selected: this run validates wiring but does not satisfy the 10-minute acceptance requirement.'
    }

    if (-not $LifecycleOnly) {
        Invoke-Checked -FilePath $python -ArgumentList @('-m', 'pip', 'check') -WorkingDirectory $backendRoot -Label 'Python dependency consistency'
        Assert-ExactDevelopmentLock $python
        Invoke-Checked -FilePath $python -ArgumentList @('-m', 'pytest', '-q') -WorkingDirectory $backendRoot -Label 'complete backend pytest'

        Invoke-Checked -FilePath $npm -ArgumentList @('ci', '--cache', $npmCache) -WorkingDirectory $frontendRoot -Label 'clean frontend install'
        Invoke-Checked -FilePath $npm -ArgumentList @('audit', '--audit-level=low') -WorkingDirectory $frontendRoot -Label 'frontend dependency audit'
        Invoke-Checked -FilePath $npm -ArgumentList @('run', 'test:coverage') -WorkingDirectory $frontendRoot -Label 'frontend tests and coverage'
        Invoke-Checked -FilePath $npm -ArgumentList @('run', 'build') -WorkingDirectory $frontendRoot -Label 'frontend type check, build, and bundle budget'
    }

    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($listener) {
        throw "Port $Port is already in use; refusing to stop or reuse an unrelated service."
    }

    New-Item -ItemType Directory -Path $resultsRoot -Force | Out-Null
    $stdoutPath = Join-Path $resultsRoot 'stage6-gate-server.out.log'
    $stderrPath = Join-Path $resultsRoot 'stage6-gate-server.err.log'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONUNBUFFERED = '1'
    $serverStart = @{
        FilePath = $python
        ArgumentList = @(
            '-m', 'uvicorn', $ServerModule,
            '--host', '127.0.0.1',
            '--port', $portArgument
        )
        WorkingDirectory = $backendRoot
        WindowStyle = 'Hidden'
        RedirectStandardOutput = $stdoutPath
        RedirectStandardError = $stderrPath
        PassThru = $true
    }
    $server = Start-Process @serverStart
    $server.Refresh()
    $serverCreationTimeUtcTicks = $server.StartTime.ToUniversalTime().Ticks
    Write-Host "[GATE] started Uvicorn PID=$($server.Id) creation_ticks=$serverCreationTimeUtcTicks port=$Port"
    Wait-ForHealth -Process $server -HealthPort $Port -TimeoutSeconds $HealthTimeoutSeconds
    Write-Host "[GATE] verified Uvicorn PID=$($server.Id) port=$Port"

    Invoke-Checked -FilePath $python -ArgumentList @(
        '-m', 'scripts.check_live_websockets',
        '--host', '127.0.0.1',
        '--port', $portArgument,
        '--timeout', '30'
    ) -WorkingDirectory $backendRoot -Label 'running HTTP/WebSocket synthetic smoke'

    $evidenceStem = if ($SoakDurationSeconds -ge 600) {
        'stage6-system-soak'
    }
    else {
        'stage6-system-soak-quick'
    }
    Invoke-Checked -FilePath $python -ArgumentList @(
        '-m', 'scripts.run_system_soak',
        '--host', '127.0.0.1',
        '--port', $portArgument,
        '--server-pid', "$($server.Id)",
        '--duration', $durationArgument,
        '--timeout', '30',
        '--json-output', (Join-Path $resultsRoot "$evidenceStem.json"),
        '--markdown-output', (Join-Path $resultsRoot "$evidenceStem.md")
    ) -WorkingDirectory $backendRoot -Label 'duration and process-memory soak'

    Write-Host '[PASS] Stage 6 automated system gate completed.'
}
catch {
    $primaryFailure = $_
}
finally {
    $cleanupFailure = $null
    try {
        if ($null -ne $server -and -not $server.HasExited) {
            $currentProcess = Get-Process -Id $server.Id -ErrorAction SilentlyContinue
            $cimProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$($server.Id)" -ErrorAction SilentlyContinue
            $live = if ($null -ne $currentProcess -and $null -ne $cimProcess) {
                [pscustomobject]@{
                    ProcessId = $cimProcess.ProcessId
                    CreationTimeUtcTicks = $currentProcess.StartTime.ToUniversalTime().Ticks
                    ExecutablePath = $cimProcess.ExecutablePath
                    CommandLine = $cimProcess.CommandLine
                }
            }
            else {
                $null
            }
            $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
            $identityArguments = @{
                LiveProcess = $live
                ExpectedExecutable = $python
                ExpectedProcessId = $server.Id
                ExpectedCreationTimeUtcTicks = $serverCreationTimeUtcTicks
                ExpectedPort = $Port
                ListeningOwnerProcessIds = @(
                    $listeners | ForEach-Object { $_.OwningProcess }
                )
            }
            $identityMatches = Test-Stage6ServerIdentity @identityArguments
            if ($identityMatches) {
                Stop-Process -Id $server.Id -Force
                if (-not $server.WaitForExit(15000)) {
                    throw "Verified Uvicorn PID=$($server.Id) did not exit within 15 seconds."
                }
                Write-Host "[GATE] stopped verified Uvicorn PID=$($server.Id)"
            }
            else {
                throw "Refused automatic cleanup because PID/creation/path/command/port-owner identity no longer matched PID=$($server.Id)."
            }
        }
    }
    catch {
        $cleanupFailure = $_
    }
    finally {
        $env:PYTHONUTF8 = $previousPythonUtf8
        $env:PYTHONUNBUFFERED = $previousPythonUnbuffered
        Write-Host '[GATE] restored inherited Python environment variables'
    }

    if ($null -ne $primaryFailure -and $null -ne $cleanupFailure) {
        throw "Primary gate failure: $($primaryFailure.Exception.Message) Cleanup also failed: $($cleanupFailure.Exception.Message)"
    }
    if ($null -ne $primaryFailure) {
        throw "Primary gate failure: $($primaryFailure.Exception.Message)"
    }
    if ($null -ne $cleanupFailure) {
        throw $cleanupFailure
    }
}
