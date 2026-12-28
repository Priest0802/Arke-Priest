# Pure boundary guards. No process launch, I/O, account or ACL changes.
function Get-DirectWaitMilliseconds([long]$Elapsed) {
    if ($Elapsed -lt 0 -or $Elapsed -ge 180000) { throw 'WORKER_TIMEOUT' }
    return [int](180000 - $Elapsed)
}
function Assert-DirectPlainMetadata([string]$FullName, [bool]$IsDirectory, [bool]$Reparse, [bool]$ExpectedDirectory) {
    if ($FullName -notmatch '^[A-Za-z]:\\' -or $FullName.Substring(2).Contains(':') -or
        $FullName.Substring(3).Contains('\\\\') -or @($FullName.Split('\') | Where-Object { $_ -in @('.','..') }).Count -or
        $IsDirectory -ne $ExpectedDirectory -or $Reparse) { throw 'PATH_REJECTED' }
}
function Assert-DirectRelease([bool]$Assigned, [bool]$Exited, [uint32]$Active) {
    if (!$Assigned -or $Exited -or $Active -ne 1) { throw 'JOB_ASSIGN_REJECTED' }
}
function Assert-DirectJobDrained([bool]$Exited, [uint32]$Active) {
    if (!$Exited -or $Active -ne 0) { throw 'PROCESS_TREE_NOT_EMPTY' }
}
