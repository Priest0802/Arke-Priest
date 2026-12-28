# Copyright (C) 2026 Koimsurai; fork-only CI helper under AGPL-3.0-only (see NOTICE).
# V3 cancellation-only: dedicated, fresh standard GitHub-hosted Windows VM. Never run on a user PC.
[CmdletBinding()]
param(
    [string]$Python,
    [string]$Candidate,
    [string]$Baseline,
    [string]$Evidence
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function OrdinaryPath([string]$Path, [bool]$Directory) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -ne $Directory -or $item.FullName -notmatch '^[A-Za-z]:\\' -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected or reparse path refused' }
    $full = $item.FullName
    $parent = [IO.Path]::GetDirectoryName($full)
    while ($parent) {
        $item = Get-Item -LiteralPath $parent -Force
        if (!$item.PSIsContainer -or $item.FullName -notmatch '^[A-Za-z]:\\' -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected or reparse ancestor refused' }
        $parent = [IO.Path]::GetDirectoryName($item.FullName)
    }
    return $full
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

function Assert-Acl([string]$Path, [bool]$Protected, [Security.AccessControl.FileSystemRights]$StandardRights) {
    $acl = Get-Acl -LiteralPath $Path
    if ($acl.AreAccessRulesProtected -ne $Protected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin @($admins.Value,$system.Value,$parentId.User.Value)) {
        throw 'ACL_REJECTED'
    }
    $rules = @($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
    if ($rules.Count -ne 4) { throw 'ACL_REJECTED' }
    foreach ($id in @($admins,$system,$parentId.User,$sid)) {
        $rights = if ($id -eq $sid) { $StandardRights } else { [Security.AccessControl.FileSystemRights]::FullControl }
        $mask = [Security.AccessControl.FileSystemAccessRule]::new($id,$rights,'Allow').FileSystemRights
        $r = @($rules | Where-Object { $_.IdentityReference.Value -ceq $id.Value })
        if ($r.Count -ne 1 -or $r[0].AccessControlType -ne 'Allow' -or
            $r[0].FileSystemRights -ne $mask -or $r[0].IsInherited -eq $Protected) { throw 'ACL_REJECTED' }
    }
}
function Set-ExactDirectoryAcl([string]$Path,[Security.AccessControl.FileSystemRights]$StandardRights) {
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($parentId.User)
    $acl.SetAccessRuleProtection($true,$false)
    foreach ($id in @($admins,$system,$parentId.User,$sid)) {
        $rights = if ($id -eq $sid) { $StandardRights } else { [Security.AccessControl.FileSystemRights]::FullControl }
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($id,$rights,'ContainerInherit,ObjectInherit','None','Allow'))
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
    Assert-Acl $Path $true $StandardRights
}

# Parent scope is the disposable, public-fork standard hosted runner only.
$expectedRef = 'refs/heads/athena/transfer-buffer-profile-same-attempt-v3-cancel'
if ($env:ARKE_PROFILE_CANCEL_OPT_IN -cne 'YES') { throw 'Separate cancellation-only opt-in missing' }
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:GITHUB_REPOSITORY -ne 'Priest0802/Arke-Priest' -or
    $env:GITHUB_REF -cne $expectedRef -or
    $env:RUNNER_OS -ne 'Windows' -or $env:RUNNER_ARCH -ne 'X64' -or
    $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:GITHUB_EVENT_NAME -ne 'push' -or
    $env:GITHUB_RUN_ATTEMPT -ne '1' -or $env:ARKE_HOSTED_STANDARD_OPT_IN -ne 'YES' -or
    $env:ARKE_BENCH_BUFFER_PROFILE -cne 'NO' -or $env:ARKE_BENCH_DISPOSABLE_VM -cne 'NO') {
    throw 'Not the reviewed dedicated GitHub-hosted Windows job'
}
$event = Get-Content -LiteralPath $env:GITHUB_EVENT_PATH -Raw | ConvertFrom-Json
if ($event.repository.private -ne $false -or $event.created -ne $true -or $event.deleted -ne $false -or $event.before -cne '0000000000000000000000000000000000000000') { throw 'Not initial creation push' }
$parentId = [Security.Principal.WindowsIdentity]::GetCurrent()
$parentPrincipal = [Security.Principal.WindowsPrincipal]::new($parentId)
if (-not $parentPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Disposable runner default administrator unavailable; no policy or privilege changes'
}
$runnerTemp = OrdinaryPath $env:RUNNER_TEMP $true
$evidenceDir = OrdinaryPath $Evidence $true
$expectedScratch = Join-Path $runnerTemp ("arke-same-attempt-v3-cancel-" + $env:GITHUB_RUN_ID + "-" + $env:GITHUB_RUN_ATTEMPT)
if ((OrdinaryPath $env:PROFILE_SCRATCH $true) -ine $expectedScratch -or
    $evidenceDir -ine (Join-Path $expectedScratch 'cancel-evidence')) { throw 'Unexpected parent evidence root' }
$admins = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
$system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
function Assert-ParentEvidenceAcl([string]$Path,[bool]$Protected) {
    $eacl = Get-Acl -LiteralPath $Path
    if ($eacl.AreAccessRulesProtected -ne $Protected -or
        $eacl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin @($admins.Value,$system.Value,$parentId.User.Value)) {
        throw 'Parent evidence ACL rejected'
    }
    $rules = @($eacl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
    if ($rules.Count -ne 3) { throw 'Parent evidence ACL rejected' }
    foreach ($id in @($admins,$system,$parentId.User)) {
        $r = @($rules | Where-Object { $_.IdentityReference.Value -ceq $id.Value })
        if ($r.Count -ne 1 -or $r[0].AccessControlType -ne 'Allow' -or
            $r[0].FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl -or
            $r[0].IsInherited -eq $Protected) { throw 'Parent evidence ACL rejected' }
    }
}
# Parent-only exact evidence directory, never grant the synthetic user
# access to the already-vetted report or public stage marker.
$eacl = [Security.AccessControl.DirectorySecurity]::new()
$eacl.SetOwner($parentId.User)
$eacl.SetAccessRuleProtection($true,$false)
foreach ($id in @($admins,$system,$parentId.User)) {
    $eacl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        $id,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
}
Set-Acl -LiteralPath $evidenceDir -AclObject $eacl
Assert-ParentEvidenceAcl $evidenceDir $true
if (@(Get-ChildItem -LiteralPath $evidenceDir -Force).Count) { throw 'Parent evidence must be new and empty' }
# Status marker contains only an independently allowlisted fixed stage.
# No diagnostic marker changes the benchmark/account/fixture behavior.
function Set-ProfileParentStage {
    param([ValidateSet('PARENT_SCRATCH','PARENT_INPUTS','PARENT_ACCOUNT','PARENT_ACL',
        'PARENT_PAYLOAD','PARENT_ENVIRONMENT','PARENT_COMMAND_LINE','PARENT_LAUNCH',
        'PARENT_WAIT','PARENT_OUTPUT','PARENT_STATUS','PARENT_DIAGNOSTIC','PARENT_RESULT',
        'PARENT_POSTVERIFY','PARENT_CLEANUP','PARENT_COMPLETE')][string]$StageName)
    # Telemetry must never interrupt exact cleanup or change a gate.
    try { Set-Content -LiteralPath (Join-Path $evidenceDir 'parent-stage.txt') -Value $StageName -Encoding ascii } catch { }
}
Set-ProfileParentStage 'PARENT_SCRATCH'
$drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($runnerTemp))
if ($drive.DriveType -ne [IO.DriveType]::Fixed -or $drive.AvailableFreeSpace -lt 8GB -or
    $drive.DriveFormat -cne 'NTFS') {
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
if ($sourceExe[0] -eq $sourceExe[1] -or
    (Get-FileHash -LiteralPath $sourceExe[0] -Algorithm SHA256).Hash -ine $env:CANDIDATE_BENCH_SHA -or
    (Get-FileHash -LiteralPath $sourceExe[1] -Algorithm SHA256).Hash -ine $env:BASELINE_BENCH_SHA) { throw 'Distinct reviewed binaries required' }
$sourceHarness = ExactFile (Join-Path $PSScriptRoot 'transfer_benchmark.py')
$sharedChildScript = ExactFile (Join-Path $PSScriptRoot 'hosted_transfer_child.py')
$childScript = ExactFile (Join-Path $PSScriptRoot 'hosted_profile_cancel_child.py')
$profileScript = ExactFile (Join-Path $PSScriptRoot 'transfer_buffer_profile.py')
$gateScript = ExactFile (Join-Path $PSScriptRoot 'hosted_profile_cancel_v3_gate.py')
$jobSource = ExactFile (Join-Path $PSScriptRoot 'direct_copyfile2_job.cs')
if ((Get-FileHash -LiteralPath $gateScript -Algorithm SHA256).Hash -ine '8636a1a983c8695aba030af805969a080757725ccf4f1c8d04841ddf8ac3430c' -or
    (Get-FileHash -LiteralPath $jobSource -Algorithm SHA256).Hash -ine 'ebaee6ecc192fbb4f0926a171a5239aea841d2d4e3265a3ca3695e084f20d322') { throw 'Gated helper hash mismatch' }
Add-Type -Path $jobSource -ErrorAction Stop | Out-Null
$pythonIdentity = @(& $pythonExe -I -S -B -c 'import platform,struct; print(platform.python_version()); print(struct.calcsize("P")*8)' 2>$null)
if ($LASTEXITCODE -ne 0 -or $pythonIdentity.Count -ne 2 -or $pythonIdentity[0] -cne '3.12.10' -or $pythonIdentity[1] -cne '64') { throw 'Python version unverified' }
$pythonVersion = $pythonIdentity[0]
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
$description = 'Disposable Arke benchmark standard account'
if ($account -cnotmatch '^ArkeBench_[0-9a-f]{10}$' -or $account.Length -gt 20 -or
    $description.Length -lt 1 -or $description.Length -gt 48) { throw 'Account parameters rejected' }
if (Test-Path -LiteralPath $stage) { throw 'Unique stage collision' }
if (Get-LocalUser -Name $account -ErrorAction SilentlyContinue) { throw 'Unique local user collision' }

$created = $null
$password = $null
$start = $null
$worker = $null
$job = $null
$assigned = $false
$payload = $null
$profileValidated = $false
try {
    # Random, one-run password only in process memory; never arguments, env, logs,
    # artifact, repository secrets, workflow annotations, or reused credentials.
    Set-ProfileParentStage 'PARENT_ACCOUNT'
    $random = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
    $password = ConvertTo-SecureString ('Aa9!' + [Convert]::ToBase64String($random)) -AsPlainText -Force
    [Array]::Clear($random,0,$random.Length)
    $created = New-LocalUser -Name $account -Password $password -AccountExpires (Get-Date).AddHours(2) -Description $description
    $sid = $created.SID
    $users = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')
    if (-not @(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count) {
        Add-LocalGroupMember -SID $users -Member $created
    }
    if (-not @(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count -or
        @(Get-LocalGroupMember -SID $admins | Where-Object SID -eq $sid).Count) {
        throw 'Standard local group membership could not be established'
    }

    Set-ProfileParentStage 'PARENT_ACL'
    New-Item -ItemType Directory -Path $stage | Out-Null
    Set-ExactDirectoryAcl $stage 'ReadAndExecute'
    $stage = OrdinaryPath $stage $true
    foreach ($folder in @('work','out','payload')) {
        $path = Join-Path $stage $folder
        New-Item -ItemType Directory -Path $path | Out-Null
        $rights = if ($folder -eq 'payload') { 'ReadAndExecute' } else { 'Modify' }
        Set-ExactDirectoryAcl $path $rights
    }

    Set-ProfileParentStage 'PARENT_PAYLOAD'
    $payload = OrdinaryPath (Join-Path $stage 'payload') $true
    foreach ($folder in @('candidate','baseline')) {
        $path = Join-Path $payload $folder
        New-Item -ItemType Directory -Path $path | Out-Null
        Assert-Acl (OrdinaryPath $path $true) $false 'ReadAndExecute'
    }
    $paths = @(
        (Join-Path $payload ('candidate\' + [IO.Path]::GetFileName($sourceExe[0]))),
        (Join-Path $payload ('baseline\' + [IO.Path]::GetFileName($sourceExe[1]))),
        (Join-Path $payload 'transfer_benchmark.py'),
        (Join-Path $payload 'hosted_profile_cancel_child.py'),
        (Join-Path $payload 'hosted_transfer_child.py'),
        (Join-Path $payload 'transfer_buffer_profile.py'),
        (Join-Path $payload 'hosted_profile_cancel_v3_gate.py')
    )
    $sources = @($sourceExe[0],$sourceExe[1],$sourceHarness,$childScript,$sharedChildScript,$profileScript,$gateScript)
    $sourceHashes = @($sources | ForEach-Object { (Get-FileHash -LiteralPath (ExactFile $_) -Algorithm SHA256).Hash })
    if ($sourceHashes[0] -ine $env:CANDIDATE_BENCH_SHA -or $sourceHashes[1] -ine $env:BASELINE_BENCH_SHA) {
        throw 'Staged executable identity changed'
    }
    for ($i=0; $i -lt $paths.Count; $i++) {
        if (Test-Path -LiteralPath $paths[$i]) { throw 'Payload must be new' }
        Copy-Item -LiteralPath $sources[$i] -Destination $paths[$i]
        Assert-Acl (ExactFile $paths[$i]) $false 'ReadAndExecute'
        if ($sourceHashes[$i] -ine (Get-FileHash -LiteralPath $paths[$i] -Algorithm SHA256).Hash) {
            throw 'Staged payload hash mismatch'
        }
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
    $allowed['ARKE_BENCH_BUFFER_PROFILE'] = 'YES'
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
    $start.StandardInputEncoding = [Text.UTF8Encoding]::new($false,$true)
    $start.Environment.Clear()
    foreach ($key in $allowed.Keys) { $start.Environment.Add($key,[string]$allowed[$key]) }
    if ($start.Environment.Count -ne $allowed.Count) { throw 'Explicit environment could not be established' }
    foreach ($key in $allowed.Keys) {
        if ($start.Environment[$key] -cne [string]$allowed[$key]) { throw 'Explicit environment mismatch' }
    }
    $candidateHash = (Get-FileHash -LiteralPath $sourceExe[0] -Algorithm SHA256).Hash.ToLowerInvariant()
    $baselineHash = (Get-FileHash -LiteralPath $sourceExe[1] -Algorithm SHA256).Hash.ToLowerInvariant()
    foreach ($value in @('-I','-S','-B',$paths[6],'run','--stage',$stage,'--windows',$windows,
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
    # Reuse proven private Job Object, no breakaway; gated child cannot
    # launch native work before exact assignment verified by the parent.
    Set-ProfileParentStage 'PARENT_LAUNCH'
    $job = [ArkeDirectJob]::new()
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $worker = [Diagnostics.Process]::Start($start)
    if ($null -eq $worker) { throw 'Alternate-account process not launched' }
    $job.Assign($worker)
    $assigned = $true
    if ($worker.HasExited -or $job.ActiveProcesses() -ne 1) { throw 'Private job assignment rejected' }
    $drainOut = $worker.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
    $drainErr = $worker.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
    Set-ProfileParentStage 'PARENT_WAIT'
    if ($clock.ElapsedMilliseconds -ge 1200000) { throw 'External 20 minute deadline' }
    $worker.StandardInput.Write("ARKE_V3_PROFILE_JOB_READY_V1`n")
    $worker.StandardInput.Flush()
    $worker.StandardInput.Close()
    $remaining = 1200000 - $clock.ElapsedMilliseconds
    if ($remaining -le 0 -or !$worker.WaitForExit([int]$remaining)) {
        $job.Terminate()
        throw 'External 20 minute deadline'
    }
    if ($job.ActiveProcesses() -ne 0) { throw 'Private job has remaining descendants' }
    $remaining = 1200000 - $clock.ElapsedMilliseconds
    if ($remaining -le 0 -or !$drainOut.Wait([int]$remaining)) { throw 'Child output deadline' }
    $remaining = 1200000 - $clock.ElapsedMilliseconds
    if ($remaining -le 0 -or !$drainErr.Wait([int]$remaining)) { throw 'Child output deadline' }
    Set-ProfileParentStage 'PARENT_OUTPUT'
    $null = OrdinaryPath $stage $true
    $null = OrdinaryPath (Join-Path $stage 'out') $true
    Set-ProfileParentStage 'PARENT_STATUS'
    $statusPath = ExactFile (Join-Path $stage 'out\standard-status.txt')
    if ((Get-Item -LiteralPath $statusPath).Length -gt 64) { throw 'Unexpected status payload' }
    $status = [IO.File]::ReadAllText($statusPath)
    $passStatus = 'PASS_PROFILE_CANCEL'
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
    if ($worker.ExitCode -ne 0 -or $status -ne $passStatus) { throw 'Standard-account check stopped' }
    $validatedDiag = $safeDiagnostic | ConvertFrom-Json
    if ($validatedDiag.schema -ne 3 -or $validatedDiag.stage -cne 'complete' -or
        $validatedDiag.reason -cne 'SUCCESS' -or $validatedDiag.verified_arms -ne 4 -or
        $validatedDiag.native_return_evidence -cne 'CLAIMED_REQUEST_ABORTED' -or
        $validatedDiag.callback_evidence -cne 'ALL_ARMS_MATCHED_SINGLE_OR_DOUBLE') { throw 'V3 completion diagnostic rejected' }
    Set-ProfileParentStage 'PARENT_RESULT'
    $report = ExactFile (Join-Path $stage 'out\private-report.json')
    if ((Get-Item -LiteralPath $report).Length -gt 1MB) { throw 'Oversize private report' }
    # Never publish arbitrary child output. Independently run only the pure schema
    # validator from the trusted source checkout and emit its allowlisted report.
    $safe = & $pythonExe -I -S -B $childScript validate-only --input $report --harness $sourceHarness --candidate-hash $candidateHash --baseline-hash $baselineHash 2>$null
    if ($LASTEXITCODE -ne 0 -or @($safe).Count -ne 1) { throw 'Independent report validation failed' }
    $resultName = 'standard-profile-cancel.json'
    $safe | Set-Content -LiteralPath (Join-Path $evidenceDir $resultName)
    Set-ProfileParentStage 'PARENT_POSTVERIFY'
    Assert-ParentEvidenceAcl $evidenceDir $true
    foreach ($entry in @(Get-ChildItem -LiteralPath $evidenceDir -Force)) {
        Assert-ParentEvidenceAcl (ExactFile $entry.FullName) $false
    }
    Assert-Acl (OrdinaryPath $stage $true) $true 'ReadAndExecute'
    Assert-Acl (OrdinaryPath (Join-Path $stage 'work') $true) $true 'Modify'
    Assert-Acl (OrdinaryPath (Join-Path $stage 'out') $true) $true 'Modify'
    Assert-Acl (OrdinaryPath $payload $true) $true 'ReadAndExecute'
    foreach ($folder in @('candidate','baseline')) {
        Assert-Acl (OrdinaryPath (Join-Path $payload $folder) $true) $false 'ReadAndExecute'
    }
    $expectedPayload = @(@('candidate','baseline','transfer_benchmark.py','hosted_profile_cancel_child.py',
           'hosted_transfer_child.py','transfer_buffer_profile.py','hosted_profile_cancel_v3_gate.py') | Sort-Object)
    $actualPayload = @(Get-ChildItem -LiteralPath $payload -Force | ForEach-Object Name | Sort-Object)
    if (Compare-Object $expectedPayload $actualPayload -CaseSensitive) { throw 'Unexpected payload inventory' }
    for ($i=0; $i -lt $paths.Count; $i++) {
        Assert-Acl (ExactFile $paths[$i]) $false 'ReadAndExecute'
        if ((Get-FileHash -LiteralPath $paths[$i] -Algorithm SHA256).Hash -ine $sourceHashes[$i] -or
            (Get-FileHash -LiteralPath (ExactFile $sources[$i]) -Algorithm SHA256).Hash -ine $sourceHashes[$i]) {
            throw 'Staged payload changed'
        }
    }
    foreach ($i in @(0,1)) {
        $folder = [IO.Path]::GetDirectoryName($paths[$i])
        $entries = @(Get-ChildItem -LiteralPath $folder -Force | ForEach-Object Name)
        if ($entries.Count -ne 1 -or $entries[0] -cne [IO.Path]::GetFileName($paths[$i])) { throw 'Unexpected executable inventory' }
    }
    if ((Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash -ine $env:BENCH_PYTHON_SHA256) { throw 'Pinned Python changed' }
    # Successful four-arm driver cleans each exact owned trial; only a
    # single session of fixed synthetic manifest/result/log files may remain.
    $sessions = @(Get-ChildItem -LiteralPath (Join-Path $stage 'work') -Force)
    if ($sessions.Count -ne 1 -or $sessions[0].Name -cnotmatch '^arke-transfer-bench-[a-z0-9_]{8,32}$') { throw 'Unexpected final work inventory' }
    $session = OrdinaryPath $sessions[0].FullName $true
    $entries = @(Get-ChildItem -LiteralPath $session -Force)
    if ($entries.Count -ne 7) { throw 'Unexpected final session inventory' }
    $fixed = @('profile-manifest.json','profile-results.jsonl','profile-summary.json')
    foreach ($name in $fixed) {
        if (@($entries | Where-Object Name -ceq $name).Count -ne 1) { throw 'Final session metadata missing' }
    }
    $logs = @($entries | Where-Object { $_.Name -cmatch '^trial-[0-9a-f]{32}\.log$' })
    if ($logs.Count -ne 4) { throw 'Final session log roster rejected' }
    foreach ($entry in $entries) {
        $null = ExactFile $entry.FullName
        $limit = if ($entry.Name -cin $fixed) { 1MB } else { 8MB }
        if ($entry.Length -gt $limit) { throw 'Session file exceeds bound' }
    }
    $actualOut = @(Get-ChildItem -LiteralPath (Join-Path $stage 'out') -Force | ForEach-Object Name | Sort-Object)
    if (Compare-Object @('diagnostics.json','private-report.json','standard-status.txt') $actualOut -CaseSensitive) {
        throw 'Unexpected child report inventory'
    }
    $profileValidated = $true
} finally {
    # Never recursively delete staged scratch, fixtures or user profiles.
    # Unsafe state remains on the disposable runner for teardown. Close the
    # private job (kill-on-close) even if timeout or parent exception.
    try {
        if ($null -ne $job) { $job.Dispose() }
        if ($null -ne $worker) {
            if (!$assigned -and !$worker.HasExited) { $worker.Kill() } # gated, exact handle only
            $worker.Dispose()
        }
        if ($profileValidated) {
            Set-ProfileParentStage 'PARENT_CLEANUP'
            $actualUser = Get-LocalUser -SID $created.SID
            if ($actualUser.SID -ne $created.SID -or $actualUser.Name -cne $account) { throw 'Synthetic account cleanup rejected' }
            Remove-LocalUser -SID $created.SID
        }
    } finally {
        if ($null -ne $start) { $start.Password = $null }
        if ($null -ne $password) { $password.Dispose() }
        $start = $null
    }
}
Set-ProfileParentStage 'PARENT_COMPLETE'
