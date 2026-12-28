# Portable pure/tiny synthetic tests: no Windows credentials, ACL or native API.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'hosted_profile_cancel_v3_postverify.ps1')
$base = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } elseif ($env:TMPDIR) { $env:TMPDIR } else { [IO.Path]::GetTempPath() }
$base = (Get-Item -LiteralPath $base -Force).FullName
$root = Join-Path $base ("arke-postverify-local-" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
$script:denyAcl = $null
$script:denyEvidence = $null
$script:denyPath = $null
# Mock Windows identity/ACL/reparse only. Real exact helper, hashes,
# roster, sizes and fixed marker parser execute on tiny owned fixtures.
function OrdinaryPath([string]$Path,[bool]$Directory) {
    if ($Path -ceq $script:denyPath) { throw 'synthetic reparse rejection' }
    $i = Get-Item -LiteralPath $Path -Force
    if ($i.PSIsContainer -ne $Directory -or ($i.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'synthetic path rejected'
    }
    return $i.FullName
}
function ExactFile([string]$Path) { OrdinaryPath $Path $false }
function Assert-Acl([string]$Path,[bool]$Protected,[object]$Rights) {
    if ($Path -ceq $script:denyAcl) { throw 'synthetic ACL/owner rejection' }
}
function Assert-ParentEvidenceAcl([string]$Path,[bool]$Protected) {
    if ($Path -ceq $script:denyEvidence) { throw 'synthetic evidence ACL rejection' }
}
function New-TinyCase([ValidateSet('Legacy','Coordinated')][string]$Mode = 'Legacy') {
    $case = Join-Path $root ([Guid]::NewGuid().ToString('N'))
    $stage = Join-Path $case 'stage'
    $payload = Join-Path $stage 'payload'
    $work = Join-Path $stage 'work'
    $out = Join-Path $stage 'out'
    $evidence = Join-Path $case 'evidence'
    $source = Join-Path $case 'sources'
    $session = Join-Path $work 'arke-transfer-bench-abcdefgh'
    foreach ($p in @($payload,$work,$out,$evidence,$source,$session,(Join-Path $payload 'candidate'),(Join-Path $payload 'baseline'))) {
        New-Item -ItemType Directory -Path $p -Force | Out-Null
    }
    $members = @('candidate/arke_platform-aaaa.exe','baseline/arke_platform-bbbb.exe','transfer_benchmark.py',
         'hosted_profile_cancel_child.py','hosted_transfer_child.py','transfer_buffer_profile.py','hosted_profile_cancel_v3_gate.py')
    if ($Mode -ceq 'Coordinated') {
        $members = @('candidate/arke_platform-aaaa.exe','baseline/arke_platform-bbbb.exe','transfer_benchmark.py',
             'hosted_coordinated_cancel_child.py','hosted_transfer_child.py','transfer_buffer_profile.py',
             'hosted_coordinated_cancel_gate.py','coordinated_cancel_protocol.py')
    }
    $paths=@();$sources=@();$hashes=@()
    for ($i=0;$i -lt $members.Count;$i++) {
        $from=Join-Path $source ("source-$i")
        $to=Join-Path $payload $members[$i]
        [IO.File]::WriteAllText($from,"synthetic-$i")
        [IO.File]::WriteAllText($to,"synthetic-$i")
        $paths+=$to;$sources+=$from;$hashes+=(Get-FileHash -LiteralPath $from -Algorithm SHA256).Hash
    }
    foreach ($name in @('profile-manifest.json','profile-results.jsonl','profile-summary.json')) {
        [IO.File]::WriteAllText((Join-Path $session $name),'synthetic')
    }
    for ($i=0;$i -lt 4;$i++) { [IO.File]::WriteAllText((Join-Path $session ('trial-'+$i.ToString('x32')+'.log')),'synthetic') }
    foreach ($name in @('diagnostics.json','private-report.json','standard-status.txt')) {
        [IO.File]::WriteAllText((Join-Path $out $name),'synthetic')
    }
    $python=Join-Path $source 'python-identity-only'
    [IO.File]::WriteAllText($python,'synthetic Python hash only')
    $result = @{ EvidenceDir=$evidence;Stage=$stage;Payload=$payload;Paths=$paths;Sources=$sources;SourceHashes=$hashes;PythonExe=$python;PythonSha=(Get-FileHash -LiteralPath $python -Algorithm SHA256).Hash }
    if ($Mode -ceq 'Coordinated') { $result['Mode'] = $Mode }
    return $result
}
$count=0
function Reject([string]$Expected,[scriptblock]$Mutate,[string]$Mode='Legacy') {
    $c=New-TinyCase $Mode
    & $Mutate $c
    $failed=$false
    try { Invoke-V3Postverify @c } catch { $failed=$true }
    $observed = Get-V3PostverifyStage $c.EvidenceDir
    if (!$failed -or $observed -cne $Expected) { throw "Expected postverify rejection/stage mismatch: expected $Expected, observed $observed, failed=$failed" }
    if (!(Test-Path -LiteralPath $c.Paths[0]) -or !(Test-Path -LiteralPath $c.Sources[0])) { throw 'Fixture unexpectedly deleted' }
    $script:denyAcl=$null;$script:denyEvidence=$null;$script:denyPath=$null
    $script:count++
}
$c=New-TinyCase
Invoke-V3Postverify @c
if ((Get-V3PostverifyStage $c.EvidenceDir) -cne 'POSTVERIFY_COMPLETE') { throw 'Expected exact valid fixture pass' }
$count++
Reject 'UNKNOWN' { param($c) $script:denyEvidence=$c.EvidenceDir }
Reject 'STAGE_ACL' { param($c) $script:denyAcl=$c.Stage }
Reject 'PAYLOAD_ACL' { param($c) $script:denyAcl=$c.Payload }
Reject 'PAYLOAD_INVENTORY' { param($c) [IO.File]::WriteAllText((Join-Path $c.Payload 'unexpected'),'synthetic') }
Reject 'PAYLOAD_HASH' { param($c) [IO.File]::WriteAllText($c.Paths[2],'changed') }
Reject 'PAYLOAD_HASH' { param($c) [IO.File]::WriteAllText($c.Sources[2],'changed') }
Reject 'PAYLOAD_HASH' { param($c) $script:denyPath=$c.Paths[2] }
Reject 'EXE_INVENTORY' { param($c) [IO.File]::WriteAllText((Join-Path (Split-Path $c.Paths[0]) 'unexpected'),'synthetic') }
Reject 'PYTHON_HASH' { param($c) [IO.File]::WriteAllText($c.PythonExe,'changed') }
Reject 'WORK_ROOT' { param($c) [IO.File]::WriteAllText((Join-Path $c.Stage 'work/unexpected'),'synthetic') }
Reject 'SESSION_ROSTER' { param($c) New-Item -ItemType Directory -Path (Join-Path $c.Stage 'work/arke-transfer-bench-abcdefgh/trial-residual') | Out-Null }
Reject 'SESSION_SIZE' { param($c) $f=[IO.File]::Open((Join-Path $c.Stage 'work/arke-transfer-bench-abcdefgh/profile-summary.json'),[IO.FileMode]::Open);try{$f.SetLength(1MB+1)}finally{$f.Dispose()} }
Reject 'OUT_ROSTER' { param($c) [IO.File]::WriteAllText((Join-Path $c.Stage 'out/unexpected'),'synthetic') }
$c=New-TinyCase
[IO.File]::WriteAllText((Join-Path $c.EvidenceDir 'postverify-stage.txt'),'PRIVATE_NOT_AN_ENUM')
if ((Get-V3PostverifyStage $c.EvidenceDir) -cne 'UNKNOWN') { throw 'Untrusted marker accepted' }
$count++
$c=New-TinyCase Coordinated
Invoke-V3Postverify @c
if ((Get-V3PostverifyStage $c.EvidenceDir) -cne 'POSTVERIFY_COMPLETE') { throw 'Expected exact coordinated fixture pass' }
$count++
Reject 'PAYLOAD_INVENTORY' { param($c) [IO.File]::WriteAllText((Join-Path $c.Payload 'hosted_profile_cancel_child.py'),'synthetic') } Coordinated
Reject 'PAYLOAD_HASH' { param($c) [IO.File]::WriteAllText($c.Paths[7],'changed') } Coordinated
Reject 'WORK_ROOT' { param($c) [IO.File]::WriteAllText((Join-Path $c.Stage 'work/private-discovery-candidate.log'),'synthetic') } Coordinated
Reject 'SESSION_ROSTER' { param($c) New-Item -ItemType Directory -Path (Join-Path $c.Stage 'work/arke-transfer-bench-abcdefgh/trial-residual') | Out-Null } Coordinated
Reject 'OUT_ROSTER' { param($c) [IO.File]::WriteAllText((Join-Path $c.Stage 'out/unexpected'),'synthetic') } Coordinated
Reject 'UNKNOWN' { param($c) $c.Mode='Legacy' } Coordinated
"$count pure/tiny postverify helper cases passed"
