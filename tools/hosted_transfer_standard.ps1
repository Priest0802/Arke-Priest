# Copyright (C) 2026 Koimsurai; fork-only CI helper under AGPL-3.0-only (see NOTICE).
# Dedicated, fresh standard GitHub-hosted Windows VM only. Never run on a user PC.
[CmdletBinding()]
param(
    [string]$Python,
    [string]$Candidate,
    [string]$Baseline,
    [string]$Evidence,
    [switch]$ProfileCancellation
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function OrdinaryPath([string]$Path, [bool]$Directory) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -ne $Directory -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Unexpected or reparse path refused"
    }
    return $item.FullName
}
function ExactFile([string]$Path) {
    OrdinaryPath $Path $false
}
function BenchmarkExe([string]$Path) {
    $full = ExactFile $Path
    if ([IO.Path]::GetFileName($full) -notmatch '^arke_platform-[a-z0-9]+\.exe$') {
        throw "Expected exact platform test executable"
    }
    return $full
}

# Parent scope is the disposable, public-fork standard hosted runner only.
$expectedRef = if ($ProfileCancellation) { 'refs/heads/athena/transfer-buffer-profile-cancel-diagnostic' } else { 'refs/heads/athena/transfer-standard-smoke-diagnostic' }
if ($ProfileCancellation -and $env:ARKE_PROFILE_CANCEL_OPT_IN -cne 'YES') { throw 'Separate cancellation-only opt-in missing' }
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:GITHUB_REPOSITORY -ne 'Priest0802/Arke-Priest' -or
    $env:GITHUB_REF -cne $expectedRef -or
    $env:RUNNER_OS -ne 'Windows' -or $env:RUNNER_ARCH -ne 'X64' -or
    $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:GITHUB_EVENT_NAME -ne 'push' -or
    $env:GITHUB_RUN_ATTEMPT -ne '1' -or $env:ARKE_HOSTED_STANDARD_OPT_IN -ne 'YES') {
    throw 'Not the reviewed dedicated GitHub-hosted Windows job'
}
$parentId = [Security.Principal.WindowsIdentity]::GetCurrent()
$parentPrincipal = [Security.Principal.WindowsPrincipal]::new($parentId)
if (-not $parentPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Disposable runner default administrator unavailable; no policy or privilege changes'
}
$runnerTemp = OrdinaryPath $env:RUNNER_TEMP $true
$evidenceDir = OrdinaryPath $Evidence $true
# Status marker contains only an independently allowlisted fixed stage.
# No diagnostic marker changes the benchmark/account/fixture behavior.
function Set-ProfileParentStage {
    param([ValidateSet('PARENT_SCRATCH','PARENT_INPUTS','PARENT_ACCOUNT','PARENT_ACL',
        'PARENT_PAYLOAD','PARENT_ENVIRONMENT','PARENT_COMMAND_LINE','PARENT_LAUNCH',
        'PARENT_WAIT','PARENT_OUTPUT','PARENT_STATUS','PARENT_DIAGNOSTIC','PARENT_RESULT',
        'PARENT_POSTVERIFY','PARENT_CLEANUP','PARENT_COMPLETE')][string]$StageName)
    if ($ProfileCancellation) {
        # Telemetry must never interrupt exact cleanup or change a gate.
        try { Set-Content -LiteralPath (Join-Path $evidenceDir 'parent-stage.txt') -Value $StageName -Encoding ascii } catch { }
    }
}
Set-ProfileParentStage 'PARENT_SCRATCH'
$drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($runnerTemp))
if ($drive.DriveType -ne [IO.DriveType]::Fixed -or $drive.AvailableFreeSpace -lt 8GB -or
    ($ProfileCancellation -and $drive.DriveFormat -cne 'NTFS')) {
    throw 'Need fixed local scratch with at least 8 GiB free; no broad disk cleanup'
}
Set-ProfileParentStage 'PARENT_INPUTS'
$pythonExe = ExactFile $Python
$toolCache = OrdinaryPath $env:RUNNER_TOOL_CACHE $true
$expectedPython = Join-Path $toolCache 'Python\3.12.10\x64\python.exe'
if ($pythonExe -ine $expectedPython -or $pythonExe -ine $env:BENCH_PYTHON_EXE -or
    (Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash -ne $env:BENCH_PYTHON_SHA256) {
    throw 'Python must be the exact reviewed pinned machine-wide hosted executable'
}
$sourceExe = @(BenchmarkExe $Candidate; BenchmarkExe $Baseline)
if ($sourceExe[0] -eq $sourceExe[1]) { throw 'Distinct reviewed binaries required' }
$sourceHarness = ExactFile (Join-Path $PSScriptRoot 'transfer_benchmark.py')
$sharedChildScript = ExactFile (Join-Path $PSScriptRoot 'hosted_transfer_child.py')
$childScript = if ($ProfileCancellation) { ExactFile (Join-Path $PSScriptRoot 'hosted_profile_cancel_child.py') } else { $sharedChildScript }
$profileScript = if ($ProfileCancellation) { ExactFile (Join-Path $PSScriptRoot 'transfer_buffer_profile.py') } else { $null }
$pythonVersion = & $pythonExe -I -S -B -c 'import platform; print(platform.python_version())'
if ($LASTEXITCODE -ne 0 -or $pythonVersion -cne '3.12.10') { throw 'Python version unverified' }
$pwshExe = ExactFile (Join-Path $PSHOME 'pwsh.exe')
@(
    "Python version: $pythonVersion",
    "Python executable SHA256: $((Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash)",
    "PowerShell version: $($PSVersionTable.PSVersion)",
    "PowerShell executable SHA256: $((Get-FileHash -LiteralPath $pwshExe -Algorithm SHA256).Hash)",
    ".NET runtime version: $([Environment]::Version)",
    "Scratch filesystem family: $(if($drive.DriveFormat -in @('NTFS','ReFS')){$drive.DriveFormat}else{'OTHER'})"
) | Set-Content -LiteralPath (Join-Path $evidenceDir 'standard-tools.txt')
$guid = [Guid]::NewGuid().ToString('N')
$stage = Join-Path $runnerTemp ("arke-standard-smoke-$guid")
$account = 'ArkeBench_' + $guid.Substring(0,10)
if (Test-Path -LiteralPath $stage) { throw 'Unique stage collision' }
if (Get-LocalUser -Name $account -ErrorAction SilentlyContinue) { throw 'Unique local user collision' }

$created = $null
$password = $null
$start = $null
$worker = $null
$completed = $false
$payload = $null
$copied = @()
$profileValidated = $false
try {
    # Random, one-run password only in process memory; never arguments, env, logs,
    # artifact, repository secrets, workflow annotations, or reused credentials.
    Set-ProfileParentStage 'PARENT_ACCOUNT'
    $random = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
    $password = ConvertTo-SecureString ('Aa9!' + [Convert]::ToBase64String($random)) -AsPlainText -Force
    [Array]::Clear($random,0,$random.Length)
    $created = New-LocalUser -Name $account -Password $password -AccountExpires (Get-Date).AddHours(2) -Description 'Disposable Arke benchmark standard account'
    $sid = $created.SID
    $users = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')
    $admins = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
    $system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
    if (-not @(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count) {
        Add-LocalGroupMember -SID $users -Member $created
    }
    if (-not @(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count -or
        @(Get-LocalGroupMember -SID $admins | Where-Object SID -eq $sid).Count) {
        throw 'Standard local group membership could not be established'
    }

    Set-ProfileParentStage 'PARENT_ACL'
    New-Item -ItemType Directory -Path $stage | Out-Null
    $acl = Get-Acl -LiteralPath $stage
    $acl.SetAccessRuleProtection($true,$false)
    foreach ($id in @($admins,$system,$parentId.User)) {
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $id,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    }
    $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        $sid,'ReadAndExecute','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $stage -AclObject $acl
    $confirmedAcl = Get-Acl -LiteralPath $stage
    if (-not $confirmedAcl.AreAccessRulesProtected) { throw 'Stage ACL inheritance not blocked' }
    $allowedSids = @($admins.Value,$system.Value,$parentId.User.Value,$sid.Value)
    foreach ($rule in $confirmedAcl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
        if ($rule.IsInherited -or $rule.IdentityReference.Value -notin $allowedSids -or
            $rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow) {
            throw 'Unexpected stage ACL entry'
        }
    }
    foreach ($folder in @('work','out','payload')) { New-Item -ItemType Directory -Path (Join-Path $stage $folder) | Out-Null }
    foreach ($folder in @('work','out')) {
        $path = Join-Path $stage $folder
        $acl = Get-Acl -LiteralPath $path
        $acl.SetAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $sid,'Modify','ContainerInherit,ObjectInherit','None','Allow'))
        Set-Acl -LiteralPath $path -AclObject $acl
    }

    Set-ProfileParentStage 'PARENT_PAYLOAD'
    $payload = OrdinaryPath (Join-Path $stage 'payload') $true
    foreach ($folder in @('candidate','baseline')) { New-Item -ItemType Directory -Path (Join-Path $payload $folder) | Out-Null }
    $paths = @(
        (Join-Path $payload ('candidate\' + [IO.Path]::GetFileName($sourceExe[0]))),
        (Join-Path $payload ('baseline\' + [IO.Path]::GetFileName($sourceExe[1]))),
        (Join-Path $payload 'transfer_benchmark.py'),
        (Join-Path $payload ([IO.Path]::GetFileName($childScript)))
    )
    $sources = @($sourceExe[0],$sourceExe[1],$sourceHarness,$childScript)
    if ($ProfileCancellation) {
        $paths += @((Join-Path $payload 'hosted_transfer_child.py'),(Join-Path $payload 'transfer_buffer_profile.py'))
        $sources += @($sharedChildScript,$profileScript)
    }
    for ($i=0; $i -lt $paths.Count; $i++) {
        Copy-Item -LiteralPath $sources[$i] -Destination $paths[$i]
        $copied += $paths[$i]
        if ((Get-FileHash -LiteralPath $sources[$i] -Algorithm SHA256).Hash -ne
            (Get-FileHash -LiteralPath $paths[$i] -Algorithm SHA256).Hash) { throw 'Staged payload hash mismatch' }
    }

    # .NET normal credential launch, not Start-Process -UseNewEnvironment.
    # Build a nonempty explicit environment block from a zeroed dictionary.
    # Do not enumerate, copy, print or inspect the host's environment values.
    Set-ProfileParentStage 'PARENT_ENVIRONMENT'
    $windows = OrdinaryPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)) $true
    $system32 = OrdinaryPath (Join-Path $windows 'System32') $true
    $work = OrdinaryPath (Join-Path $stage 'work') $true
    # CreateProcessWithLogonW otherwise supplies HOMEDRIVE/HOMEPATH from
    # its working directory. Specify that exact unique scratch path ourselves.
    $homeDrive = [IO.Path]::GetPathRoot($work).TrimEnd('\')
    $homePath = $work.Substring($homeDrive.Length)
    if ($homeDrive -notmatch '^[A-Za-z]:$' -or -not $homePath.StartsWith('\') -or $homePath.StartsWith('\\')) {
        throw 'Expected ordinary local scratch drive and path'
    }
    $hostName = [Environment]::MachineName
    $tracking = $env:RUNNER_TRACKING_ID
    if ($tracking -and $tracking -notmatch '^[A-Za-z0-9_.:-]{1,128}$') { throw 'Unexpected runner tracking identifier format' }
    $allowed = @{
        SYSTEMROOT = $windows; WINDIR = $windows
        SYSTEMDRIVE = [IO.Path]::GetPathRoot($windows).TrimEnd('\')
        COMSPEC = (ExactFile (Join-Path $system32 'cmd.exe'))
        PATH = "$system32;$windows"; TEMP = $work; TMP = $work
        HOMEDRIVE = $homeDrive; HOMEPATH = $homePath
        USERNAME = $account; USERDOMAIN = $hostName
        ARKE_BENCH_DISPOSABLE_VM = 'YES'; ARKE_CHANNEL = 'dev'
    }
    if ($tracking) { $allowed['RUNNER_TRACKING_ID'] = $tracking }
    if ($ProfileCancellation) { $allowed['ARKE_BENCH_BUFFER_PROFILE'] = 'YES' }
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $pythonExe
    $start.WorkingDirectory = $work
    $start.UseShellExecute = $false
    $start.UserName = $account
    $start.Domain = $hostName
    $start.Password = $password
    $start.LoadUserProfile = $true
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.Environment.Clear()
    foreach ($key in $allowed.Keys) { $start.Environment.Add($key,[string]$allowed[$key]) }
    if ($start.Environment.Count -ne $allowed.Count) { throw 'Explicit environment could not be established' }
    foreach ($key in $allowed.Keys) {
        if ($start.Environment[$key] -cne [string]$allowed[$key]) { throw 'Explicit environment mismatch' }
    }
    $candidateHash = (Get-FileHash -LiteralPath $sourceExe[0] -Algorithm SHA256).Hash.ToLowerInvariant()
    $baselineHash = (Get-FileHash -LiteralPath $sourceExe[1] -Algorithm SHA256).Hash.ToLowerInvariant()
    foreach ($value in @('-I','-S','-B',$paths[3],'run','--stage',$stage,'--windows',$windows,
            '--account',$account,'--machine',$hostName,'--sid',$sid.Value,
            '--candidate',$paths[0],'--baseline',$paths[1],'--candidate-hash',$candidateHash,
            '--baseline-hash',$baselineHash)) { $start.ArgumentList.Add([string]$value) }
    if ($tracking) { $start.ArgumentList.Add('--tracking'); $start.ArgumentList.Add($tracking) }
    # CreateProcessWithLogonW documents a 1024-character command line limit.
    # These are fixed ordinary paths/validated identifiers with no quotes and
    # no trailing separators; allow space plus a pair of quotes per argument.
    Set-ProfileParentStage 'PARENT_COMMAND_LINE'
    $argumentLength = $pythonExe.Length + 3
    foreach ($value in $start.ArgumentList) {
        if ($value.Contains('"') -or $value.EndsWith('\')) { throw 'Unexpected launch argument shape' }
        $argumentLength += $value.Length + 3
    }
    if ($argumentLength -ge 1024) { throw 'Alternate-account command line would exceed documented limit' }
    # Child stdout/stderr are drained to null, never exposed to the public log.
    Set-ProfileParentStage 'PARENT_LAUNCH'
    $worker = [Diagnostics.Process]::Start($start)
    if ($null -eq $worker) { throw 'Alternate-account process not launched' }
    $worker.StandardInput.Close()
    $drainOut = $worker.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
    $drainErr = $worker.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
    Set-ProfileParentStage 'PARENT_WAIT'
    if (-not $worker.WaitForExit(1200000)) {
        if (-not $worker.HasExited) { & "$env:SystemRoot\System32\taskkill.exe" /PID $worker.Id /T /F | Out-Null }
        throw 'Standard-account benchmark exceeded 20 minute outer timeout; VM teardown handles retained scratch'
    }
    Set-ProfileParentStage 'PARENT_OUTPUT'
    $completed = $true
    $null = OrdinaryPath $stage $true
    $null = OrdinaryPath (Join-Path $stage 'out') $true
    if (-not ($drainOut.Wait(5000) -and $drainErr.Wait(5000))) { throw 'Child output streams did not close' }
    Set-ProfileParentStage 'PARENT_STATUS'
    $statusPath = ExactFile (Join-Path $stage 'out\standard-status.txt')
    if ((Get-Item -LiteralPath $statusPath).Length -gt 64) { throw 'Unexpected status payload' }
    $status = [IO.File]::ReadAllText($statusPath)
    $passStatus = if ($ProfileCancellation) { 'PASS_PROFILE_CANCEL' } else { 'PASS_STANDARD_SMOKE' }
    if ($status -notin @($passStatus,'FAIL_ENVIRONMENT','FAIL_TOKEN','FAIL_PREFLIGHT','FAIL_HARNESS','FAIL_SCHEMA')) {
        throw 'Unexpected status value'
    }
    $status | Set-Content -LiteralPath (Join-Path $evidenceDir 'standard-status.txt')
    # Independently validate only fixed reason codes, flags and bounded counters.
    # Do not publish stdout/stderr, raw fixture logs, arbitrary error text or paths.
    Set-ProfileParentStage 'PARENT_DIAGNOSTIC'
    $diagnostic = ExactFile (Join-Path $stage 'out\diagnostics.json')
    if ((Get-Item -LiteralPath $diagnostic).Length -gt 16KB) { throw 'Oversize diagnostic evidence' }
    $safeDiagnostic = & $pythonExe -I -S -B $childScript validate-diagnostic --input $diagnostic 2>$null
    if ($LASTEXITCODE -ne 0 -or @($safeDiagnostic).Count -ne 1) { throw 'Independent diagnostic validation failed' }
    $safeDiagnostic | Set-Content -LiteralPath (Join-Path $evidenceDir 'standard-diagnostics.json')
    Get-Content -LiteralPath (Join-Path $evidenceDir 'standard-diagnostics.json')
    if ($worker.ExitCode -ne 0 -or $status -ne $passStatus) { throw "Standard-account check stopped: $status" }
    Set-ProfileParentStage 'PARENT_RESULT'
    $report = ExactFile (Join-Path $stage 'out\private-report.json')
    if ((Get-Item -LiteralPath $report).Length -gt 1MB) { throw 'Oversize private report' }
    # Never publish arbitrary child output. Independently run only the pure schema
    # validator from the trusted source checkout and emit its allowlisted report.
    $safe = & $pythonExe -I -S -B $childScript validate-only --input $report --harness $sourceHarness --candidate-hash $candidateHash --baseline-hash $baselineHash 2>$null
    if ($LASTEXITCODE -ne 0 -or @($safe).Count -ne 1) { throw 'Independent report validation failed' }
    $resultName = if ($ProfileCancellation) { 'standard-profile-cancel.json' } else { 'standard-smoke.json' }
    $safe | Set-Content -LiteralPath (Join-Path $evidenceDir $resultName)
    Set-ProfileParentStage 'PARENT_POSTVERIFY'
    # Ensure exact executable/source hashes survived the child and stage is still plain.
    for ($i=0; $i -lt $paths.Count; $i++) {
        if ((Get-FileHash -LiteralPath (ExactFile $paths[$i]) -Algorithm SHA256).Hash -ne
            (Get-FileHash -LiteralPath $sources[$i] -Algorithm SHA256).Hash) { throw 'Staged payload changed' }
    }
    Get-Content -LiteralPath (Join-Path $evidenceDir 'standard-status.txt')
    Get-Content -LiteralPath (Join-Path $evidenceDir $resultName)
    $profileValidated = $true
} finally {
    # Remove only exact synthetic account and our copied, plain payload files when
    # child has terminated. Harness itself cleans only successfully verified trials.
    # Retained failures, user profile, and small logs disappear with the fresh VM;
    # never recursively delete a user-writable tree or touch machine-wide paths.
    # Preserve failed operational stage; indicate cleanup only after successful validation.
    if ($profileValidated) { Set-ProfileParentStage 'PARENT_CLEANUP' }
    try {
        if ($completed -or $null -eq $worker) {
            foreach ($file in $copied) {
                if (Test-Path -LiteralPath $file -PathType Leaf) {
                    $null = OrdinaryPath ([IO.Path]::GetDirectoryName($file)) $true
                    Remove-Item -LiteralPath (ExactFile $file)
                }
            }
        }
    } finally {
        try {
            if ($null -ne $created) { Remove-LocalUser -SID $created.SID }
        } finally {
            if ($null -ne $start) { $start.Password = $null }
            if ($null -ne $password) { $password.Dispose() }
            $start = $null
        }
    }
}
Set-ProfileParentStage 'PARENT_COMPLETE'
