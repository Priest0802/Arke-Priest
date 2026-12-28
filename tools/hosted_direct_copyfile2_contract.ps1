# Fork-only disposable standard hosted Windows runner. No user-machine use.
[CmdletBinding()]
param([string]$Python)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$stageCode = 'PARENT_GUARD'
$worker = $job = $password = $start = $created = $null
$assigned = $false
$exitCode = 1
$public = $null
$utf8 = [Text.UTF8Encoding]::new($false,$true)
$prefix = 'ARKE_DIRECT_COPYFILE2_SUPERVISOR_V1 '
function OrdinaryPath([string]$Path, [bool]$Directory) {
    $item = Get-Item -LiteralPath $Path -Force
    Assert-DirectPlainMetadata $item.FullName $item.PSIsContainer ([bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) $Directory
    $full = $item.FullName
    $parent = [IO.Path]::GetDirectoryName($full)
    while ($parent) {
        $ancestor = Get-Item -LiteralPath $parent -Force
        Assert-DirectPlainMetadata $ancestor.FullName $ancestor.PSIsContainer ([bool]($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint)) $true
        $parent = [IO.Path]::GetDirectoryName($ancestor.FullName)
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
try {
    # Refuse before any account, native helper or scratch creation.
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:GITHUB_REPOSITORY -cne 'Priest0802/Arke-Priest' -or
        $env:GITHUB_REF -cne 'refs/heads/athena/direct-copyfile2-contract-account-fix' -or
        $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows' -or
        $env:RUNNER_ARCH -cne 'X64' -or $env:GITHUB_EVENT_NAME -cne 'push' -or
        $env:GITHUB_RUN_ATTEMPT -cne '1' -or $env:ARKE_DIRECT_COPYFILE2_OPT_IN -cne 'YES' -or
        $env:ARKE_BENCH_BUFFER_PROFILE -cne 'NO' -or $env:ARKE_PROFILE_CANCEL_OPT_IN -cne 'NO' -or
        $env:ARKE_HOSTED_STANDARD_OPT_IN -cne 'NO') { throw 'PARENT_GUARD' }
    $event = Get-Content -LiteralPath $env:GITHUB_EVENT_PATH -Raw | ConvertFrom-Json
    if ($event.repository.private -ne $false -or $event.created -ne $true -or $event.deleted -ne $false -or
        $event.before -cne '0000000000000000000000000000000000000000') { throw 'PARENT_GUARD' }
    . (Join-Path $PSScriptRoot 'direct_copyfile2_supervisor_policy.ps1')
    $stageCode = 'PARENT_INPUTS'
    $parentId = [Security.Principal.WindowsIdentity]::GetCurrent()
    $parentPrincipal = [Security.Principal.WindowsPrincipal]::new($parentId)
    if (!$parentPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'PARENT_GUARD' }
    $runnerTemp = OrdinaryPath $env:RUNNER_TEMP $true
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($runnerTemp))
    if ($drive.DriveType -ne 'Fixed' -or $drive.DriveFormat -cne 'NTFS' -or $drive.AvailableFreeSpace -lt 512MB) { throw 'SCRATCH_REJECTED' }
    $toolCache = OrdinaryPath $env:RUNNER_TOOL_CACHE $true
    $pythonExe = OrdinaryPath $Python $false
    if ($pythonExe -ine (Join-Path $toolCache 'Python\3.12.10\x64\python.exe') -or
        $pythonExe -ine $env:BENCH_PYTHON_EXE -or $env:BENCH_PYTHON_SHA256 -cnotmatch '^[0-9a-fA-F]{64}$' -or
        (Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash -ine $env:BENCH_PYTHON_SHA256) { throw 'PYTHON_REJECTED' }
    $identity = @(& $pythonExe -I -S -B -c 'import platform,struct;print(platform.python_version());print(struct.calcsize("P")*8)' 2>$null)
    if ($LASTEXITCODE -ne 0 -or $identity.Count -ne 2 -or $identity[0] -cne '3.12.10' -or $identity[1] -cne '64') { throw 'PYTHON_REJECTED' }
    # All inputs pinned by workflow prior to launch and independently rechecked
    # against immutable exact digests; no arbitrary payload path argument.
    $hashes = [ordered]@{
        'direct_copyfile2_contract.py' = '43263ddeb8bcd50179bab6b823c5d9941a06ff611e14842b2a6b803532e00ee2'
        'hosted_transfer_child.py' = '12c862f6a4aba0a8d58c7b5374102080d9ce6f5963e45fc6fb1f403ec29df2d9'
        'transfer_benchmark.py' = '04c372c891c5080f04cf2121bf78621b72835a1b898c044fd0ca6c8983cbca8c'
        'direct_copyfile2_host_boundary.py' = '19d77c30e279b6a3094734d1cbcc9994215de4a816e9ad6121ba42ca2b57d9d2'
    }
    foreach ($name in $hashes.Keys) {
        $src = OrdinaryPath (Join-Path $PSScriptRoot $name) $false
        if ((Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash -ine $hashes[$name]) { throw 'PAYLOAD_REJECTED' }
    }
    $helper = OrdinaryPath (Join-Path $PSScriptRoot 'direct_copyfile2_job.cs') $false
    if ((Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash -ine 'ebaee6ecc192fbb4f0926a171a5239aea841d2d4e3265a3ca3695e084f20d322') { throw 'JOB_HELPER_REJECTED' }
    Add-Type -Path $helper -ErrorAction Stop | Out-Null

    $stageCode = 'PARENT_ACCOUNT_PARAMETERS'
    $guid = [Guid]::NewGuid().ToString('N')
    $nonce = [Guid]::NewGuid().ToString('N')
    $stage = Join-Path $runnerTemp ("arke-standard-smoke-$guid")
    $account = 'ArkeDirect_' + $guid.Substring(0,9)
    $description = 'Disposable direct CopyFile2 test'
    Assert-DirectAccountParameters $account $description
    $stageCode = 'PARENT_ACCOUNT_COLLISION'
    if (Test-Path -LiteralPath $stage) { throw 'SCRATCH_REJECTED' }
    if (Get-LocalUser -Name $account -ErrorAction SilentlyContinue) { throw 'ACCOUNT_COLLISION' }
    $stageCode = 'PARENT_ACCOUNT_CREDENTIAL'
    $random = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
    $password = ConvertTo-SecureString ('Aa9!' + [Convert]::ToBase64String($random)) -AsPlainText -Force
    [Array]::Clear($random,0,$random.Length)
    $stageCode = 'PARENT_ACCOUNT_CREATE'
    $created = New-LocalUser -Name $account -Password $password -AccountExpires (Get-Date).AddHours(2) -Description $description
    $stageCode = 'PARENT_ACCOUNT_GROUP_CHECK'
    $sid = $created.SID
    $users = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')
    $admins = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
    $system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
    if (!@(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count) { Add-LocalGroupMember -SID $users -Member $created }
    if (!@(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count -or
        @(Get-LocalGroupMember -SID $admins | Where-Object SID -eq $sid).Count) { throw 'ACCOUNT_REJECTED' }
    $stageCode = 'PARENT_ACL'
    New-Item -ItemType Directory -Path $stage | Out-Null
    Set-ExactDirectoryAcl $stage 'ReadAndExecute'
    $stage = OrdinaryPath $stage $true
    $work = Join-Path $stage 'work'
    $payload = Join-Path $stage 'payload'
    foreach ($folder in @($work,$payload)) { New-Item -ItemType Directory -Path $folder | Out-Null }
    Set-ExactDirectoryAcl $work 'Modify'
    Set-ExactDirectoryAcl $payload 'ReadAndExecute'
    $work = OrdinaryPath $work $true
    $payload = OrdinaryPath $payload $true
    $stageCode = 'PARENT_PAYLOAD'
    foreach ($name in $hashes.Keys) {
        $dest = Join-Path $payload $name
        if (Test-Path -LiteralPath $dest) { throw 'PAYLOAD_REJECTED' }
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $dest
        $dest = OrdinaryPath $dest $false
        Assert-Acl $dest $false 'ReadAndExecute'
        if ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -ine $hashes[$name]) { throw 'PAYLOAD_REJECTED' }
    }

    $stageCode = 'PARENT_ENVIRONMENT'
    $windows = OrdinaryPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)) $true
    $system32 = OrdinaryPath (Join-Path $windows 'System32') $true
    $homeDrive = [IO.Path]::GetPathRoot($work).TrimEnd('\')
    $homePath = $work.Substring($homeDrive.Length)
    if ($homeDrive -notmatch '^[A-Za-z]:$' -or !$homePath.StartsWith('\') -or $homePath.StartsWith('\\')) { throw 'ENVIRONMENT_REJECTED' }
    $hostName = [Environment]::MachineName
    $tracking = [string]$env:RUNNER_TRACKING_ID
    if ($tracking -and $tracking -cnotmatch '^[A-Za-z0-9_.:-]{1,128}$') { throw 'ENVIRONMENT_REJECTED' }
    $allowed = @{
        SYSTEMROOT=$windows; WINDIR=$windows; SYSTEMDRIVE=[IO.Path]::GetPathRoot($windows).TrimEnd('\')
        COMSPEC=(OrdinaryPath (Join-Path $system32 'cmd.exe') $false)
        PATH="$system32;$windows"; TEMP=$work; TMP=$work; HOMEDRIVE=$homeDrive; HOMEPATH=$homePath
        USERNAME=$account; USERDOMAIN=$hostName; ARKE_BENCH_DISPOSABLE_VM='YES'; ARKE_CHANNEL='dev'
        ARKE_DIRECT_COPYFILE2_OPT_IN='YES'
    }
    if ($tracking) { $allowed['RUNNER_TRACKING_ID']=$tracking }
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName=$pythonExe; $start.WorkingDirectory=$work; $start.UseShellExecute=$false
    $start.UserName=$account; $start.Domain=$hostName; $start.Password=$password
    $start.LoadUserProfile=$true; $start.CreateNoWindow=$true
    $start.RedirectStandardInput=$true; $start.RedirectStandardOutput=$true; $start.RedirectStandardError=$true
    $start.StandardInputEncoding=$utf8; $start.StandardOutputEncoding=$utf8
    $start.Environment.Clear()
    foreach ($key in $allowed.Keys) { $start.Environment.Add($key,[string]$allowed[$key]) }
    if ($start.Environment.Count -ne $allowed.Count) { throw 'ENVIRONMENT_REJECTED' }
    foreach ($key in $allowed.Keys) { if ($start.Environment[$key] -cne [string]$allowed[$key]) { throw 'ENVIRONMENT_REJECTED' } }
    foreach ($value in @('-I','-S','-B',(Join-Path $payload 'direct_copyfile2_host_boundary.py'),'gate',
        '--stage',$stage,'--windows',$windows,'--account',$account,'--machine',$hostName,'--sid',$sid.Value,
        '--tracking',$tracking,'--nonce',$nonce)) { $start.ArgumentList.Add([string]$value) }
    $length = $pythonExe.Length + 3
    foreach ($value in $start.ArgumentList) {
        if ($value.Contains('"') -or $value.EndsWith('\')) { throw 'COMMAND_LINE_REJECTED' }
        $length += $value.Length + 3
    }
    if ($length -ge 1024) { throw 'COMMAND_LINE_REJECTED' }
    # Parent's private job has KILL_ON_JOB_CLOSE and no breakaway. Child is
    # blocked on stdin before it can run native code or start another process.
    $stageCode = 'PARENT_JOB'
    $job = [ArkeDirectJob]::new()
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $worker = [Diagnostics.Process]::Start($start)
    if ($null -eq $worker) { throw 'LAUNCH_REJECTED' }
    $job.Assign($worker)
    $assigned = $true
    Assert-DirectRelease $assigned $worker.HasExited ($job.ActiveProcesses())
    $output = [ArkeDirectJob]::ReadBounded($worker.StandardOutput,8192)
    $drain = $worker.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
    $stageCode = 'PARENT_WAIT'
    $null = Get-DirectWaitMilliseconds $clock.ElapsedMilliseconds
    $worker.StandardInput.Write("ARKE_DIRECT_JOB_READY_V1`n")
    $worker.StandardInput.Flush()
    $worker.StandardInput.Close()
    if (!$worker.WaitForExit((Get-DirectWaitMilliseconds $clock.ElapsedMilliseconds))) {
        $stageCode = 'WORKER_TIMEOUT'
        $job.Terminate()
        throw 'WORKER_TIMEOUT'
    }
    $stageCode = 'PARENT_TREE'
    Assert-DirectJobDrained $worker.HasExited ($job.ActiveProcesses())
    if ($clock.ElapsedMilliseconds -ge 180000) { $stageCode = 'WORKER_TIMEOUT'; throw 'WORKER_TIMEOUT' }
    if (!$output.Wait((Get-DirectWaitMilliseconds $clock.ElapsedMilliseconds)) -or !$drain.Wait((Get-DirectWaitMilliseconds $clock.ElapsedMilliseconds))) { $stageCode='WORKER_TIMEOUT'; throw 'WORKER_TIMEOUT' }
    $nativeExit = $worker.ExitCode
    if ($nativeExit -notin @(0,1,2)) { throw 'CHILD_EXIT_REJECTED' }

    $stageCode = 'PARENT_POSTVERIFY'
    Assert-Acl (OrdinaryPath $stage $true) $true 'ReadAndExecute'
    Assert-Acl (OrdinaryPath $work $true) $true 'Modify'
    Assert-Acl (OrdinaryPath $payload $true) $true 'ReadAndExecute'
    if (Compare-Object @('payload','work') @(Get-ChildItem -LiteralPath $stage -Force | ForEach-Object Name | Sort-Object) -CaseSensitive) { throw 'SCRATCH_REJECTED' }
    $actual = @(Get-ChildItem -LiteralPath $payload -Force | ForEach-Object Name | Sort-Object)
    if (Compare-Object @($hashes.Keys | Sort-Object) $actual -CaseSensitive) { throw 'PAYLOAD_REJECTED' }
    foreach ($name in $hashes.Keys) {
        $dest = OrdinaryPath (Join-Path $payload $name) $false
        Assert-Acl $dest $false 'ReadAndExecute'
        if ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -ine $hashes[$name] -or
            (Get-FileHash -LiteralPath (OrdinaryPath (Join-Path $PSScriptRoot $name) $false) -Algorithm SHA256).Hash -ine $hashes[$name]) { throw 'PAYLOAD_REJECTED' }
    }
    if ((Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash -ine $env:BENCH_PYTHON_SHA256) { throw 'PYTHON_REJECTED' }
    $stageCode = 'PARENT_REPORT'
    # The trusted validator is a separate process; never relay raw output.
    $verify = [Diagnostics.ProcessStartInfo]::new()
    $verify.FileName=$pythonExe; $verify.UseShellExecute=$false; $verify.WorkingDirectory=$PSScriptRoot
    $verify.Environment.Clear()
    foreach ($key in @("SYSTEMROOT","WINDIR","SYSTEMDRIVE","COMSPEC","PATH")) { $verify.Environment.Add($key,[string]$allowed[$key]) }
    $verify.RedirectStandardInput=$true; $verify.RedirectStandardOutput=$true; $verify.RedirectStandardError=$true
    $verify.StandardInputEncoding=$utf8; $verify.StandardOutputEncoding=$utf8
    foreach ($value in @('-I','-S','-B',(Join-Path $PSScriptRoot 'direct_copyfile2_host_boundary.py'),'validate',[string]$nativeExit)) { $verify.ArgumentList.Add($value) }
    $validator = [Diagnostics.Process]::Start($verify)
    try {
        $vout = [ArkeDirectJob]::ReadBounded($validator.StandardOutput,8192)
        $verr = $validator.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $validator.StandardInput.Write($output.Result)
        $validator.StandardInput.Close()
        if (!$validator.WaitForExit(10000) -or !$vout.Wait(1000) -or !$verr.Wait(1000) -or $validator.ExitCode -ne 0) { throw 'REPORT_REJECTED' }
        $safe = $vout.Result.TrimEnd([char[]]@([char]13,[char]10))
        if (!$safe.StartsWith($prefix) -or $safe.Contains("`n") -or $safe.Contains("`r")) { throw 'REPORT_REJECTED' }
        $report = $safe.Substring($prefix.Length) | ConvertFrom-Json
        if ($report.schema -ne 1 -or $report.supervisor_status -cne 'VALIDATED' -or $report.child_exit -ne $nativeExit) { throw 'REPORT_REJECTED' }
    } finally {
        if ($null -ne $validator) {
            if (!$validator.HasExited) { $validator.Kill(); $null=$validator.WaitForExit(1000) }
            $validator.Dispose()
        }
    }
    # Remove only this newly created exact synthetic account after safe
    # validated COMPLETE. On stop/inconclusive unsafe, retain all stage paths
    # and account for disposable teardown (account expires automatically).
    if ($report.child.status -ceq 'COMPLETE' -and $nativeExit -in @(0,2)) {
        if (@(Get-ChildItem -LiteralPath (OrdinaryPath $work $true) -Force).Count) { throw 'SCRATCH_REJECTED' }
        $stageCode = 'PARENT_ACCOUNT_CLEANUP'
        $actualUser = Get-LocalUser -SID $created.SID
        if ($actualUser.SID -ne $created.SID -or $actualUser.Name -cne $account) { throw 'ACCOUNT_REJECTED' }
        Remove-LocalUser -SID $created.SID
    }
    $public = $safe
    $exitCode = $nativeExit
} catch {
    if ($_.Exception.Message -ceq "WORKER_TIMEOUT") { $stageCode = "WORKER_TIMEOUT" }
    # Stage code is fixed by trusted code only. Do not print exception/paths.
    $public = $prefix + (@{schema=1;supervisor_status='STOPPED';stage=$stageCode;child=$null} | ConvertTo-Json -Compress)
    $exitCode=1
} finally {
    try {
        if ($null -ne $job) { $job.Dispose() } # kill-on-close covers any remaining assigned descendants
        if ($null -ne $worker) {
            if (!$assigned -and !$worker.HasExited) {
                # Startup gate was never released; kill only exact process handle.
                $worker.Kill()
            }
            $worker.Dispose()
        }
    } catch {
        $public = $prefix + '{"schema":1,"supervisor_status":"STOPPED","stage":"PARENT_JOB_CLEANUP","child":null}'
        $exitCode=1
    }
    if ($null -ne $start) { $start.Password=$null }
    if ($null -ne $password) { $password.Dispose() }
}
Write-Host $public
exit $exitCode
