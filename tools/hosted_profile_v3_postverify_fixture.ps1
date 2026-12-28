# Review-only tiny standard-account postverify fixture. No Rust/native test launch.
param([string]$Python,[string]$Evidence)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
$created=$password=$start=$worker=$job=$null
$assigned=$positive=$negative=$proof=$passed=$false
$stageCode='PARENT_GUARD'
$evidenceDir=$null
$utf8=[Text.UTF8Encoding]::new($false,$true)
try {
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:GITHUB_REPOSITORY -cne 'Priest0802/Arke-Priest' -or
        $env:GITHUB_REF -cne 'refs/heads/athena/transfer-buffer-profile-v3-postverify-fixture' -or
        $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows' -or
        $env:RUNNER_ARCH -cne 'X64' -or $env:GITHUB_EVENT_NAME -cne 'push' -or $env:GITHUB_RUN_ATTEMPT -cne '1' -or
        $env:ARKE_PROFILE_POSTVERIFY_FIXTURE_OPT_IN -cne 'YES' -or
        $env:ARKE_BENCH_DISPOSABLE_VM -cne 'NO' -or $env:ARKE_BENCH_BUFFER_PROFILE -cne 'NO' -or
        $env:ARKE_HOSTED_STANDARD_OPT_IN -cne 'NO' -or $env:ARKE_PROFILE_CANCEL_OPT_IN -cne 'NO') { throw 'Fixture guard rejected' }
    $event=Get-Content -LiteralPath $env:GITHUB_EVENT_PATH -Raw | ConvertFrom-Json
    if ($event.repository.private -ne $false -or $event.created -ne $true -or $event.deleted -ne $false -or
        $event.before -cne '0000000000000000000000000000000000000000') { throw 'Fixture guard rejected' }
    $helper=Join-Path $PSScriptRoot 'hosted_profile_cancel_v3_postverify.ps1'
    if ((Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash -ine '4bf8703918b601352436a74d8f7441e8ca11141997346c66193054572477de24') { throw 'Exact helper rejected' }
    . $helper
    $stageCode='PARENT_INPUTS'
    $parentId=[Security.Principal.WindowsIdentity]::GetCurrent()
    $principal=[Security.Principal.WindowsPrincipal]::new($parentId)
    if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Default runner privilege rejected' }
    $admins=[Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
    $system=[Security.Principal.SecurityIdentifier]::new('S-1-5-18')
    $runnerTemp=OrdinaryPath $env:RUNNER_TEMP $true
    $scratch=OrdinaryPath $env:PROFILE_POSTVERIFY_SCRATCH $true
    $expectedScratch=Join-Path $runnerTemp ("arke-v3-postverify-fixture-"+$env:GITHUB_RUN_ID+"-"+$env:GITHUB_RUN_ATTEMPT)
    $evidenceDir=OrdinaryPath $Evidence $true
    if ($scratch -ine $expectedScratch -or $evidenceDir -ine (Join-Path $expectedScratch 'evidence')) { throw 'Exact fixture scratch rejected' }
    $drive=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($runnerTemp))
    if ($drive.DriveType -ne 'Fixed' -or $drive.DriveFormat -cne 'NTFS' -or $drive.AvailableFreeSpace -lt 512MB) { throw 'Fixture disk rejected' }
    $toolCache=OrdinaryPath $env:RUNNER_TOOL_CACHE $true
    $pythonExe=ExactFile $Python
    $pythonSha=$env:BENCH_PYTHON_SHA256
    if ($pythonExe -ine (Join-Path $toolCache 'Python\3.12.10\x64\python.exe') -or $pythonExe -ine $env:BENCH_PYTHON_EXE -or
        $pythonSha -cnotmatch '^[0-9a-fA-F]{64}$' -or (Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash -ine $pythonSha) {
        throw 'Pinned Python rejected'
    }
    $identity=@(& $pythonExe -I -S -B -c 'import platform,struct;print(platform.python_version());print(struct.calcsize("P")*8)' 2>$null)
    if ($LASTEXITCODE -ne 0 -or $identity.Count -ne 2 -or $identity[0] -cne '3.12.10' -or $identity[1] -cne '64') { throw 'Python rejected' }
    $jobSource=ExactFile (Join-Path $PSScriptRoot 'direct_copyfile2_job.cs')
    $fixtureSource=ExactFile (Join-Path $PSScriptRoot 'hosted_profile_v3_postverify_fixture_child.py')
    if ((Get-FileHash -LiteralPath $jobSource -Algorithm SHA256).Hash -ine 'ebaee6ecc192fbb4f0926a171a5239aea841d2d4e3265a3ca3695e084f20d322' -or
        (Get-FileHash -LiteralPath $fixtureSource -Algorithm SHA256).Hash -ine 'd4c92f84fe27247f2f19b74334cf6d2158512464d7f85355c1a4170c70f18931') { throw 'Exact fixture source rejected' }
    Add-Type -Path $jobSource -ErrorAction Stop | Out-Null

    # Parent-only evidence and tiny dummy sources, no synthetic account access.
    function Set-ParentOnly([string]$Path) {
        $a=[Security.AccessControl.DirectorySecurity]::new()
        $a.SetOwner($parentId.User)
        $a.SetAccessRuleProtection($true,$false)
        foreach ($id in @($admins,$system,$parentId.User)) {
            $a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
                $id,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
        }
        Set-Acl -LiteralPath $Path -AclObject $a
        Assert-ParentEvidenceAcl $Path $true
    }
    if (@(Get-ChildItem -LiteralPath $evidenceDir -Force).Count) { throw 'Evidence must be new' }
    Set-ParentOnly $evidenceDir
    $sourceRoot=Join-Path $scratch 'dummy-sources'
    if (Test-Path -LiteralPath $sourceRoot) { throw 'Dummy source collision' }
    New-Item -ItemType Directory -Path $sourceRoot | Out-Null
    Set-ParentOnly $sourceRoot
    $dummyA=Join-Path $sourceRoot 'arke_platform-aaaaaaaa.exe'
    $dummyB=Join-Path $sourceRoot 'arke_platform-bbbbbbbb.exe'
    # These are plain tiny text data, NEVER executed or installed.
    [IO.File]::WriteAllText($dummyA,'synthetic dummy candidate',$utf8)
    [IO.File]::WriteAllText($dummyB,'synthetic dummy baseline',$utf8)

    $stageCode='PARENT_ACCOUNT'
    $guid=[Guid]::NewGuid().ToString('N')
    $stage=Join-Path $runnerTemp ("arke-standard-smoke-"+$guid)
    $account='ArkeBench_'+$guid.Substring(0,10)
    $description='Disposable postverify fixture'
    if ($account -cnotmatch '^ArkeBench_[0-9a-f]{10}$' -or $account.Length -gt 20 -or $description.Length -gt 48 -or
        (Test-Path -LiteralPath $stage) -or (Get-LocalUser -Name $account -ErrorAction SilentlyContinue)) { throw 'Account fixture rejected' }
    $random=[Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
    $password=ConvertTo-SecureString ('Aa9!'+[Convert]::ToBase64String($random)) -AsPlainText -Force
    [Array]::Clear($random,0,$random.Length)
    $created=New-LocalUser -Name $account -Password $password -AccountExpires (Get-Date).AddHours(2) -Description $description
    $sid=$created.SID
    $users=[Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')
    if (!@(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count) { Add-LocalGroupMember -SID $users -Member $created }
    if (!@(Get-LocalGroupMember -SID $users | Where-Object SID -eq $sid).Count -or
        @(Get-LocalGroupMember -SID $admins | Where-Object SID -eq $sid).Count) { throw 'Standard account membership rejected' }
    $stageCode='PARENT_ACL'
    New-Item -ItemType Directory -Path $stage | Out-Null
    Set-ExactDirectoryAcl $stage 'ReadAndExecute'
    $stage=OrdinaryPath $stage $true
    foreach ($folder in @('work','out','payload')) {
        $p=Join-Path $stage $folder
        New-Item -ItemType Directory -Path $p | Out-Null
        $rights=if ($folder -eq 'payload') {'ReadAndExecute'} else {'Modify'}
        Set-ExactDirectoryAcl $p $rights
    }
    $payload=OrdinaryPath (Join-Path $stage 'payload') $true
    $work=OrdinaryPath (Join-Path $stage 'work') $true
    $out=OrdinaryPath (Join-Path $stage 'out') $true
    foreach ($folder in @('candidate','baseline')) {
        $p=Join-Path $payload $folder
        New-Item -ItemType Directory -Path $p | Out-Null
        Assert-Acl (OrdinaryPath $p $true) $false 'ReadAndExecute'
    }
    $stageCode='PARENT_PAYLOAD'
    $paths=@(
        (Join-Path $payload 'candidate\arke_platform-aaaaaaaa.exe'),
        (Join-Path $payload 'baseline\arke_platform-bbbbbbbb.exe'),
        (Join-Path $payload 'transfer_benchmark.py'),
        (Join-Path $payload 'hosted_profile_cancel_child.py'),
        (Join-Path $payload 'hosted_transfer_child.py'),
        (Join-Path $payload 'transfer_buffer_profile.py'),
        # Exact expected roster name, but tiny fixture writer bytes only.
        (Join-Path $payload 'hosted_profile_cancel_v3_gate.py')
    )
    $sources=@($dummyA,$dummyB,(Join-Path $PSScriptRoot 'transfer_benchmark.py'),
        (Join-Path $PSScriptRoot 'hosted_profile_cancel_child.py'),
        (Join-Path $PSScriptRoot 'hosted_transfer_child.py'),
        (Join-Path $PSScriptRoot 'transfer_buffer_profile.py'),$fixtureSource)
    $sourceHashes=@($sources|ForEach-Object {(Get-FileHash -LiteralPath (ExactFile $_) -Algorithm SHA256).Hash})
    for($i=0;$i -lt $paths.Count;$i++) {
        if(Test-Path -LiteralPath $paths[$i]){throw 'Payload must be new'}
        Copy-Item -LiteralPath $sources[$i] -Destination $paths[$i]
        Assert-Acl (ExactFile $paths[$i]) $false 'ReadAndExecute'
        if((Get-FileHash -LiteralPath $paths[$i] -Algorithm SHA256).Hash -ine $sourceHashes[$i]){throw 'Payload hash rejected'}
    }
    $windows=OrdinaryPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)) $true
    $system32=OrdinaryPath (Join-Path $windows 'System32') $true
    $homeDrive=[IO.Path]::GetPathRoot($work).TrimEnd('\')
    $homePath=$work.Substring($homeDrive.Length)
    if ($homeDrive -notmatch '^[A-Za-z]:$' -or !$homePath.StartsWith('\') -or $homePath.StartsWith('\\')) { throw 'Environment rejected' }
    $hostName=[Environment]::MachineName
    $tracking=[string]$env:RUNNER_TRACKING_ID
    if ($tracking -and $tracking -cnotmatch '^[A-Za-z0-9_.:-]{1,128}$') { throw 'Environment rejected' }
    $allowed=@{SYSTEMROOT=$windows;WINDIR=$windows;SYSTEMDRIVE=[IO.Path]::GetPathRoot($windows).TrimEnd('\')
        COMSPEC=(ExactFile (Join-Path $system32 'cmd.exe'));PATH="$system32;$windows";TEMP=$work;TMP=$work
        HOMEDRIVE=$homeDrive;HOMEPATH=$homePath;USERNAME=$account;USERDOMAIN=$hostName
        ARKE_BENCH_DISPOSABLE_VM='NO';ARKE_CHANNEL='dev';ARKE_PROFILE_POSTVERIFY_FIXTURE_OPT_IN='YES'}
    if ($tracking) {$allowed['RUNNER_TRACKING_ID']=$tracking}
    $start=[Diagnostics.ProcessStartInfo]::new()
    $start.FileName=$pythonExe;$start.WorkingDirectory=$work;$start.UseShellExecute=$false
    $start.UserName=$account;$start.Domain=$hostName;$start.Password=$password
    $start.LoadUserProfile=$true;$start.CreateNoWindow=$true
    $start.RedirectStandardInput=$true;$start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true
    $start.StandardInputEncoding=$utf8
    $start.Environment.Clear()
    foreach($key in $allowed.Keys){$start.Environment.Add($key,[string]$allowed[$key])}
    if($start.Environment.Count -ne $allowed.Count){throw 'Environment rejected'}
    foreach($key in $allowed.Keys){if($start.Environment[$key] -cne [string]$allowed[$key]){throw 'Environment rejected'}}
    foreach($v in @('-I','-S','-B',$paths[6],'--stage',$stage,'--windows',$windows,'--account',$account,'--machine',$hostName,'--sid',$sid.Value)){
        $start.ArgumentList.Add([string]$v)
    }
    if($tracking){$start.ArgumentList.Add('--tracking');$start.ArgumentList.Add($tracking)}
    $length=$pythonExe.Length+3
    foreach($v in $start.ArgumentList){if($v.Contains('"') -or $v.EndsWith('\')){throw 'Command line rejected'};$length+=$v.Length+3}
    if($length -ge 1024){throw 'Command line rejected'}
    $stageCode='PARENT_LAUNCH'
    $job=[ArkeDirectJob]::new()
    $clock=[Diagnostics.Stopwatch]::StartNew()
    $worker=[Diagnostics.Process]::Start($start)
    if($null -eq $worker){throw 'Fixture launch rejected'}
    $job.Assign($worker);$assigned=$true
    if($worker.HasExited -or $job.ActiveProcesses() -ne 1){throw 'Private job rejected'}
    $drainOut=$worker.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
    $drainErr=$worker.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
    $stageCode='PARENT_WAIT'
    if($clock.ElapsedMilliseconds -ge 120000){throw 'Fixture timeout'}
    $worker.StandardInput.Write("ARKE_V3_POSTVERIFY_FIXTURE_READY_V1`n")
    $worker.StandardInput.Flush();$worker.StandardInput.Close()
    $remaining=120000-$clock.ElapsedMilliseconds
    if($remaining -le 0 -or !$worker.WaitForExit([int]$remaining)){$job.Terminate();throw 'Fixture timeout'}
    if($job.ActiveProcesses() -ne 0){throw 'Private job descendants remain'}
    $remaining=120000-$clock.ElapsedMilliseconds
    if($remaining -le 0 -or !$drainOut.Wait([int]$remaining)){throw 'Fixture timeout'}
    $remaining=120000-$clock.ElapsedMilliseconds
    if($remaining -le 0 -or !$drainErr.Wait([int]$remaining)){throw 'Fixture timeout'}
    $stageCode='PARENT_PROOF'
    if($worker.ExitCode -ne 0){throw 'Fixture child rejected'}
    $proofText='{"schema":1,"classification":"FIXTURE_ONLY","proof":{"standard_identity_verified":true,"medium_integrity":true,"administrator":false,"exact_environment_verified":true}}'
    foreach($entry in @(@('diagnostics.json',$proofText),@('private-report.json','{"classification":"FIXTURE_ONLY"}'),@('standard-status.txt','POSTVERIFY_FIXTURE_ONLY'))){
        $p=ExactFile (Join-Path $out $entry[0])
        if((Get-Item -LiteralPath $p).Length -gt 4096 -or [IO.File]::ReadAllText($p) -cne $entry[1]){throw 'Tiny fixture proof rejected'}
    }
    $proof=$true
    $stageCode='POSITIVE_POSTVERIFY'
    Invoke-V3Postverify -EvidenceDir $evidenceDir -Stage $stage -Payload $payload -Paths $paths -Sources $sources -SourceHashes $sourceHashes -PythonExe $pythonExe -PythonSha $pythonSha
    $positive=$true
    # Explicit negative, only in this owned tiny fixture: an extra work
    # entry must reject at WORK_ROOT. Retain it for disposable teardown.
    $stageCode='NEGATIVE_POSTVERIFY'
    $unexpected=Join-Path $work 'unexpected-tiny-entry'
    $f=[IO.File]::Open($unexpected,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write)
    try {$bytes=[Text.Encoding]::ASCII.GetBytes('intentional negative fixture');$f.Write($bytes,0,$bytes.Length)} finally {$f.Dispose()}
    $rejected=$false
    try { Invoke-V3Postverify -EvidenceDir $evidenceDir -Stage $stage -Payload $payload -Paths $paths -Sources $sources -SourceHashes $sourceHashes -PythonExe $pythonExe -PythonSha $pythonSha } catch {$rejected=$true}
    if(!$rejected -or (Get-V3PostverifyStage $evidenceDir) -cne 'WORK_ROOT'){throw 'Expected negative rejection absent'}
    $negative=$true
} catch {
    if($stageCode -in @('POSITIVE_POSTVERIFY','NEGATIVE_POSTVERIFY') -and $null -ne $evidenceDir){
        $stageCode=Get-V3PostverifyStage $evidenceDir
    }
} finally {
    try {
        if($positive -and $negative -and $proof){$stageCode='JOB_DISPOSE'}
        if($null -ne $job){$job.Dispose()}
        if($null -ne $worker){if(!$assigned -and !$worker.HasExited){$worker.Kill()};$worker.Dispose()}
        if($positive -and $negative -and $proof){
            $stageCode='ACCOUNT_CLEANUP'
            $actual=Get-LocalUser -SID $created.SID
            if($actual.SID -ne $created.SID -or $actual.Name -cne $account){throw 'Account identity rejected'}
            Remove-LocalUser -SID $created.SID
            $stageCode='COMPLETE';$passed=$true
        }
    } catch {$passed=$false}
    if($null -ne $start){$start.Password=$null}
    if($null -ne $password){$password.Dispose()}
}
# Parent-only fixed evidence, no child strings, paths, hashes or timing.
# On an unsafe evidence ACL or missing stage, workflow emits UNKNOWN.
try {
    if($null -eq $evidenceDir){throw 'Evidence unavailable'}
    Assert-ParentEvidenceAcl $evidenceDir $true
    $resultFile=Join-Path $evidenceDir 'fixture-summary.json'
    if(Test-Path -LiteralPath $resultFile){throw 'Evidence collision'}
    $proofValue=if($proof){@{standard_identity_verified=$true;medium_integrity=$true;administrator=$false;exact_environment_verified=$true}}else{$null}
    $result=@{schema=1;classification='POSTVERIFY_FIXTURE_ONLY';gate=if($passed){'PASSED'}else{'STOPPED'}
        stage=$stageCode;positive_verified=$positive;negative_verified=$negative;proof=$proofValue}
    $f=[IO.File]::Open($resultFile,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write)
    try {$bytes=$utf8.GetBytes(($result|ConvertTo-Json -Depth 5 -Compress));$f.Write($bytes,0,$bytes.Length)}finally{$f.Dispose()}
    Assert-ParentEvidenceAcl (ExactFile $resultFile) $false
} catch {$passed=$false}
if(!$passed){throw 'Tiny postverify fixture stopped'}
