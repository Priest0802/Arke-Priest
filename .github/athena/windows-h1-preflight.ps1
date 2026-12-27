# Athena H1: reviewed ignored-native fixture gate. This script never enables a broad ignored run.
# Only the first list command is unfiltered, and it lists (does not execute) tests.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function Write-ReviewLog {
    param([string]$Message)
    Write-Host $Message
    Add-Content -LiteralPath 'ci-evidence/preflight.log' -Value $Message
}

function Read-ExpectedRoster {
    param([string]$Path, [int]$Count)
    $rows = @(Get-Content -LiteralPath $Path)
    if ($rows.Count -ne $Count -or @($rows | Sort-Object -CaseSensitive -Unique).Count -ne $Count) {
        throw "Reviewed roster count/uniqueness mismatch at $Path"
    }
    foreach ($row in $rows) {
        if ($row -cnotmatch '^arke-(app|core|indexd|platform|remote) [A-Za-z0-9_]+(::[A-Za-z0-9_]+)+$') {
            throw "Invalid reviewed test identity at $Path"
        }
    }
    return $rows
}

function Read-SelectedIgnoredTests {
    param([string]$JsonPath)
    # Nextest 0.9.154 list JSON: rust-suites[*].testcases[*].filter-match.status.
    # Do not use test-count or the count of all listed tests as an execution allowlist.
    $meta = Get-Content -LiteralPath $JsonPath -Raw | ConvertFrom-Json -AsHashtable
    if ($meta -isnot [System.Collections.IDictionary] -or -not $meta.Contains('rust-suites')) {
        throw 'Unrecognized nextest test-list JSON'
    }
    $selected = [System.Collections.Generic.List[string]]::new()
    foreach ($suite in $meta['rust-suites'].Values) {
        if ($suite -isnot [System.Collections.IDictionary]) { throw 'Unrecognized test suite' }
        if (-not $suite.Contains('testcases')) {
            if ($suite['status'] -ceq 'listed') { throw 'Listed suite has no testcases' }
            continue
        }
        foreach ($entry in $suite['testcases'].GetEnumerator()) {
            $case = $entry.Value
            if ($case -isnot [System.Collections.IDictionary] -or -not $case.Contains('filter-match') -or -not $case.Contains('ignored')) {
                throw 'Unrecognized nextest testcase'
            }
            $status = $case['filter-match']['status']
            if ($status -ceq 'matches') {
                if ($case['ignored'] -isnot [bool] -or -not $case['ignored'] -or $suite['kind'] -cne 'lib' -or $suite['status'] -cne 'listed') {
                    throw 'A matched test is not an ignored library testcase'
                }
                if ([string]::IsNullOrEmpty($suite['package-name']) -or [string]::IsNullOrEmpty($entry.Key)) {
                    throw 'A matched test has no package or name'
                }
                $selected.Add("$($suite['package-name']) $($entry.Key)")
            } elseif ($status -cne 'mismatch') {
                throw 'Unrecognized nextest filter-match status'
            }
        }
    }
    return $selected.ToArray()
}

function Assert-ExactRoster {
    param([string[]]$Expected, [string[]]$Actual, [string]$Label)
    $expectedSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    $actualSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    foreach ($row in $Expected) {
        if (-not $expectedSet.Add($row)) { throw "$Label expected roster has duplicate identity" }
    }
    foreach ($row in $Actual) {
        if (-not $actualSet.Add($row)) { throw "$Label actual roster has duplicate identity" }
    }
    if ($Expected.Count -ne $Actual.Count -or -not $actualSet.SetEquals($expectedSet)) {
        Write-ReviewLog "$Label mismatch: expected $($Expected.Count), got $($Actual.Count)"
        foreach ($row in $Expected) { if (-not $actualSet.Contains($row)) { Write-ReviewLog "Missing: $row" } }
        foreach ($row in $Actual) { if (-not $expectedSet.Contains($row)) { Write-ReviewLog "Unexpected: $row" } }
        throw "$Label exact roster mismatch; execution not authorized"
    }
    Write-ReviewLog "$Label exact roster verified ($($Actual.Count) unique identities)"
}

function New-ExactFilter {
    param([string[]]$Roster)
    $clauses = foreach ($row in $Roster) {
        $package, $test = $row -split ' ', 2
        "(package(=$package) & kind(=lib) & test(=$test))"
    }
    return ($clauses -join ' | ')
}

try {
    # A source checkout on any other environment/ref must stop before building/listing.
    if ($env:RUNNER_OS -cne 'Windows' -or $env:RUNNER_ARCH -cne 'X64' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:GITHUB_REPOSITORY -cne 'Priest0802/Arke-Priest' -or $env:GITHUB_REF -cne 'refs/heads/athena/windows-test-gaps' -or $env:GITHUB_EVENT_NAME -cne 'push' -or $env:GITHUB_RUN_ATTEMPT -cne '1') {
        throw 'Requires the first attempt on the reviewed GitHub-hosted Windows branch push'
    }
    if ($env:ARKE_CHANNEL -cne 'dev' -or -not [string]::IsNullOrEmpty($env:ARKE_RELEASES_REPO)) {
        throw 'Development channel and disabled update repository required'
    }
    $unexpectedEnv = @(Get-ChildItem Env: | Where-Object { ($_.Name -like 'ARKE_*' -and $_.Name -notin @('ARKE_CHANNEL','ARKE_RELEASES_REPO')) -or $_.Name -like 'NEXTEST_*' -or $_.Name -eq 'CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUNNER' })
    if ($unexpectedEnv.Count -ne 0) {
        # Names only. Never print any ambient variable's value.
        throw "Unexpected test-affecting environment names: $($unexpectedEnv.Name -join ', ')"
    }
    $allExpected = @(Read-ExpectedRoster '.github/athena/windows-ignored-roster.txt' 93)
    $eightExpected = @(Read-ExpectedRoster '.github/athena/windows-h1-allowlist.txt' 8)
    if (@($eightExpected | Where-Object { $_ -cnotin $allExpected }).Count -ne 0) {
        throw 'Focused roster is not a subset of reviewed 93'
    }
    # Ensure the separate USN case and every other intentionally deferred category remain excluded.
    $approved = @(
        'arke-app tests::live_preview_save::replace_file_w',
        'arke-app tests::live_preview_save::temp_file_renamed_over_it',
        'arke-app tests::live_preview_save::word_rename_dance',
        'arke-app tests::live_preview_save::written_in_place',
        'arke-app tests::virtual_drop::zip_folder_items_are_taken_like_a_drop',
        'arke-platform windows::fast_copy::tests::a_copy_stuck_opening_a_file_returns_once_cancelled',
        'arke-platform windows::open_together::tests::files_in_different_folders_have_one_default_command',
        'arke-platform windows::open_together::tests::files_of_one_folder_have_one_default_command'
    )
    Assert-ExactRoster $approved $eightExpected 'Review allowlist file'

    # Unique, local, disposable runner scratch; no shared or user filesystem paths.
    if ($env:GITHUB_RUN_ID -notmatch '^[0-9]+$') { throw 'Invalid run ID' }
    $root = [System.IO.Path]::GetFullPath($env:RUNNER_TEMP)
    if ($root.StartsWith('\\') -or -not (Test-Path -LiteralPath $root -PathType Container)) { throw 'Expected a local runner temp root' }
    $scratch = [System.IO.Path]::GetFullPath((Join-Path $root "athena-h1-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"))
    $prefix = $root.TrimEnd([char[]]@('\','/')) + [System.IO.Path]::DirectorySeparatorChar
    if (-not $scratch.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase) -or (Test-Path -LiteralPath $scratch)) { throw 'Scratch must be a new child of runner temp' }
    New-Item -ItemType Directory -Path $scratch | Out-Null
    if (((Get-Item -LiteralPath $scratch).Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Scratch may not be a reparse point' }
    $env:TEMP = $scratch
    $env:TMP = $scratch
    Write-ReviewLog 'Unique local runner scratch established; TEMP and TMP restricted'

    $allJson = Join-Path $scratch 'all-ignored.json'
    $focusedJson = Join-Path $scratch 'focused-ignored.json'
    # This first command builds/lists all test binaries with locked dependencies. It does not run tests.
    cargo +1.100.0 nextest list --locked --workspace --profile ci --config-file .config/nextest.toml --user-config-file none --run-ignored only --message-format json 1> $allJson 2> ci-evidence/list-all.stderr.log
    if ($LASTEXITCODE -ne 0) { throw "Full ignored list failed ($LASTEXITCODE)" }
    $allActual = @(Read-SelectedIgnoredTests $allJson)
    $allActual | Sort-Object -CaseSensitive | Set-Content -LiteralPath 'ci-evidence/ignored-roster.log'
    Assert-ExactRoster $allExpected $allActual 'All ignored tests'

    # Match exact reviewed package, lib kind and full name, never a substring.
    $filter = New-ExactFilter $eightExpected
    # Dependencies were materialized by the list step; require offline for focused validation and execution.
    cargo +1.100.0 nextest list --locked --offline --workspace --profile ci --config-file .config/nextest.toml --user-config-file none --run-ignored only -E $filter --message-format json 1> $focusedJson 2> ci-evidence/list-filtered.stderr.log
    if ($LASTEXITCODE -ne 0) { throw "Focused ignored list failed ($LASTEXITCODE)" }
    $focusedActual = @(Read-SelectedIgnoredTests $focusedJson)
    $focusedActual | Sort-Object -CaseSensitive | Set-Content -LiteralPath 'ci-evidence/allowlist-roster.log'
    Assert-ExactRoster $eightExpected $focusedActual 'Focused ignored tests'

    $reportPaths = @('target/nextest/ci/junit.xml','target/x86_64-pc-windows-msvc/nextest/ci/junit.xml')
    if (@($reportPaths | Where-Object { Test-Path -LiteralPath $_ }).Count -ne 0) { throw 'Unexpected pre-existing JUnit report; refusing stale evidence' }
    # No test execution can be reached before both exact checks succeed. No retry of a live-native fixture.
    Write-ReviewLog 'Proceeding with exactly eight preflight-matched tests, serial, offline, no retries; no USN case'
    cargo +1.100.0 nextest run --locked --offline --workspace --profile ci --config-file .config/nextest.toml --user-config-file none --run-ignored only --test-threads 1 --retries 0 --no-tests=fail -E $filter 2>&1 | Tee-Object -FilePath ci-evidence/test.log
    $runCode = $LASTEXITCODE

    $reports = @($reportPaths | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })
    if ($reports.Count -ne 1) { throw "Expected one fresh focused JUnit report; found $($reports.Count); nextest exit $runCode" }
    Copy-Item -LiteralPath $reports[0] -Destination 'ci-evidence/junit.xml'
    [xml]$junit = Get-Content -LiteralPath 'ci-evidence/junit.xml' -Raw
    $executed = @($junit.SelectNodes('/testsuites/testsuite/testcase') | Where-Object { $null -eq $_.SelectSingleNode('skipped') } | ForEach-Object { "$($_.GetAttribute('classname')) $($_.GetAttribute('name'))" })
    Assert-ExactRoster $eightExpected $executed 'Executed JUnit cases'
    if ($runCode -ne 0 -or $junit.DocumentElement.GetAttribute('failures') -ne '0' -or $junit.DocumentElement.GetAttribute('errors') -ne '0') {
        throw "Focused tests did not pass (nextest exit $runCode)"
    }
    Write-ReviewLog 'Eight reviewed fixture cases passed; no other ignored test run'
} catch {
    Write-ReviewLog "STOP: $($_.Exception.Message)"
    throw
}
