# Fork-only CI helper under AGPL-3.0-only (see NOTICE).
# Pure selector: no command launch or filesystem operations.
function Select-ExactHostedPython {
    [CmdletBinding()]
    param([string[]]$CommandPaths, [string]$ExpectedPath)
    if ([string]::IsNullOrWhiteSpace($ExpectedPath)) { throw 'Missing exact pinned Python path' }
    $matches = @($CommandPaths | Where-Object {
        [string]::Equals($_,$ExpectedPath,[StringComparison]::OrdinalIgnoreCase)
    })
    if ($matches.Count -ne 1) { throw 'Expected exactly one pinned Python application candidate' }
    return [string]$matches[0]
}

function Get-PinnedHostedPython {
    [CmdletBinding()]
    param([string]$ToolCache)
    # Hosted image 20261213.340.1 and run 52196196035 document Python 3.12.10.
    # No fallback to other Python installs, aliases, PATH order or downloads.
    $root = Get-Item -LiteralPath $ToolCache -Force -ErrorAction Stop
    if (-not $root.PSIsContainer -or $root.FullName -notmatch '^[A-Za-z]:\\' -or
        ($root.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Expected ordinary local hosted tool-cache root' }
    $path = $root.FullName
    foreach ($component in @('Python','3.12.10','x64','python.exe')) {
        $path = Join-Path $path $component
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            $item.PSIsContainer -ne ($component -ne 'python.exe')) { throw 'Unexpected pinned Python path component' }
        $path = $item.FullName
    }
    $candidates = @(Get-Command python -CommandType Application -All -ErrorAction Stop |
        ForEach-Object { [string]$_.Source })
    $selected = Select-ExactHostedPython -CommandPaths $candidates -ExpectedPath $path
    $identity = @(& $selected -I -S -B -c 'import platform,struct; print(platform.python_version()); print(struct.calcsize("P")*8)')
    if ($LASTEXITCODE -ne 0 -or $identity.Count -ne 2 -or $identity[0] -cne '3.12.10' -or $identity[1] -cne '64') {
        throw 'Pinned Python version or architecture mismatch'
    }
    return [string]$selected
}
