# Pure selector regression tests (no filesystem, account, interpreter or workflow actions).
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'hosted_python_selector.ps1')
$expected = 'C:\hostedtoolcache\windows\Python\3.12.10\x64\python.exe'
$others = @('C:\Python\python.exe','C:\hostedtoolcache\windows\Python\3.13.17\x64\python.exe')
$selected = Select-ExactHostedPython -CommandPaths @($others + $expected) -ExpectedPath $expected
if ($selected -isnot [string] -or $selected -cne $expected) { throw 'Must return exactly one pinned scalar path' }
$selected = Select-ExactHostedPython -CommandPaths @($expected.ToLowerInvariant()) -ExpectedPath $expected
if ($selected -ine $expected) { throw 'Windows path case-insensitive match failed' }
foreach ($case in @(
        @{paths=$others; expected=$expected},
        @{paths=@($expected,$expected); expected=$expected},
        @{paths=@($expected,$expected.ToUpperInvariant()); expected=$expected},
        @{paths=@($expected); expected=''},
        @{paths=@('C:\hostedtoolcache\windows\Python\3.12.10\x64\python.exe.evil'); expected=$expected},
        @{paths=@('C:\hostedtoolcache\windows\Python\3.12.10\x86\python.exe'); expected=$expected}
    )) {
    $rejected = $false
    try { $null = Select-ExactHostedPython -CommandPaths $case.paths -ExpectedPath $case.expected } catch { $rejected = $true }
    if (-not $rejected) { throw 'Ambiguous, missing or non-exact Python selection accepted' }
}
'8 pure Python selector cases passed'
