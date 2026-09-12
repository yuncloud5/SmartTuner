Set-StrictMode -Version Latest

function Test-Stage6ServerIdentity {
    [CmdletBinding()]
    param(
        [AllowNull()]
        [object]$LiveProcess,

        [Parameter(Mandatory = $true)]
        [string]$ExpectedExecutable,

        [Parameter(Mandatory = $true)]
        [int]$ExpectedProcessId,

        [Parameter(Mandatory = $true)]
        [Int64]$ExpectedCreationTimeUtcTicks,

        [Parameter(Mandatory = $true)]
        [int]$ExpectedPort,

        [AllowNull()]
        [int[]]$ListeningOwnerProcessIds = $null
    )

    if ($null -eq $LiveProcess) {
        return $false
    }
    # Commands are sourced from Win32_Process.CommandLine.  Match separate
    # whitespace-delimited tokens instead of a wildcard so that, for example,
    # ``--port 180870`` cannot authorize cleanup of the server for port 18087.
    # ``--port=18087`` is accepted as the equivalent conventional spelling.
    # A port-listener snapshot is mandatory, but an empty snapshot is legitimate
    # during failed startup: PID, creation time, executable and command tokens
    # are still sufficient to clean up the process that this gate just started.
    if ($null -eq $ListeningOwnerProcessIds) {
        return $false
    }
    $creationProperty = $LiveProcess.PSObject.Properties['CreationTimeUtcTicks']
    if ($null -eq $creationProperty) {
        return $false
    }
    $commandLine = [string]$LiveProcess.CommandLine
    $uvicornTokenPattern = '(?i)(?:^|\s)uvicorn(?=\s|$)'
    $portTokenPattern = '(?i)(?:^|\s)--port(?:\s+|=)' +
        [regex]::Escape([string]$ExpectedPort) + '(?=\s|$)'
    $portOwnerMatches = (
        $ListeningOwnerProcessIds.Count -eq 0 -or
        $ListeningOwnerProcessIds -contains $ExpectedProcessId
    )
    return (
        $LiveProcess.ProcessId -eq $ExpectedProcessId -and
        [Int64]$creationProperty.Value -eq $ExpectedCreationTimeUtcTicks -and
        $LiveProcess.ExecutablePath -eq $ExpectedExecutable -and
        [regex]::IsMatch($commandLine, $uvicornTokenPattern) -and
        [regex]::IsMatch($commandLine, $portTokenPattern) -and
        $portOwnerMatches
    )
}

Export-ModuleMember -Function Test-Stage6ServerIdentity
