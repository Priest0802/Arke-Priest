# Exact test-runner ACL/path/postverify helper, extracted from failed V3
# actual supervisor. No native copy, account creation or execution here.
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
# Fixed observation only, never a gate weakening or raw error output.
$script:V3PostverifyStages = @('EVIDENCE_ACL','STAGE_ACL','PAYLOAD_ACL','PAYLOAD_INVENTORY','PAYLOAD_HASH','EXE_INVENTORY','PYTHON_HASH','WORK_ROOT','SESSION_ROSTER','SESSION_SIZE','OUT_ROSTER','POSTVERIFY_COMPLETE','JOB_DISPOSE','ACCOUNT_CLEANUP','COMPLETE')
function Set-V3PostverifyStage([string]$EvidenceDir,[string]$Stage) {
    if ($Stage -cnotin $script:V3PostverifyStages) { throw 'Unknown postverify stage' }
    try {
        $null = OrdinaryPath $EvidenceDir $true
        Assert-ParentEvidenceAcl $EvidenceDir $true
        $marker = Join-Path $EvidenceDir 'postverify-stage.txt'
        if (Test-Path -LiteralPath $marker) {
            Assert-ParentEvidenceAcl (ExactFile $marker) $false
        }
        Set-Content -LiteralPath $marker -Value $Stage -Encoding ascii
    } catch { } # marker is best effort; never replaces actual verification
}
function Get-V3PostverifyStage([string]$EvidenceDir) {
    try {
        $null = OrdinaryPath $EvidenceDir $true
        Assert-ParentEvidenceAcl $EvidenceDir $true
        $marker = ExactFile (Join-Path $EvidenceDir 'postverify-stage.txt')
        Assert-ParentEvidenceAcl $marker $false
        if ((Get-Item -LiteralPath $marker).Length -gt 64) { return 'UNKNOWN' }
        $text = [IO.File]::ReadAllText($marker,[Text.Encoding]::ASCII)
        if ($text.EndsWith("`r`n")) { $text = $text.Substring(0,$text.Length-2) }
        elseif ($text.EndsWith("`n")) { $text = $text.Substring(0,$text.Length-1) }
        if ($text -cin $script:V3PostverifyStages) { return $text }
    } catch { }
    return 'UNKNOWN'
}

function Invoke-V3Postverify {
    [CmdletBinding()]
    param([string]$EvidenceDir,[string]$Stage,[string]$Payload,
          [string[]]$Paths,[string[]]$Sources,[string[]]$SourceHashes,
          [string]$PythonExe,[string]$PythonSha,
          [ValidateSet('Legacy','Coordinated')][string]$Mode = 'Legacy')
    # Existing ACL helpers deliberately use exact caller identity variables
    # (admins, system, parentId.User, sid) established by the sealed supervisor.
    $count = if ($Mode -ceq 'Coordinated') { 8 } else { 7 }
    if ($Paths.Count -ne $count -or $Sources.Count -ne $count -or $SourceHashes.Count -ne $count) {
        throw 'Exact payload roster required'
    }
    Set-V3PostverifyStage $evidenceDir 'EVIDENCE_ACL'
    Assert-ParentEvidenceAcl $evidenceDir $true
    foreach ($entry in @(Get-ChildItem -LiteralPath $evidenceDir -Force)) {
        Assert-ParentEvidenceAcl (ExactFile $entry.FullName) $false
    }
    Set-V3PostverifyStage $evidenceDir 'STAGE_ACL'
    Assert-Acl (OrdinaryPath $stage $true) $true 'ReadAndExecute'
    Assert-Acl (OrdinaryPath (Join-Path $stage 'work') $true) $true 'Modify'
    Assert-Acl (OrdinaryPath (Join-Path $stage 'out') $true) $true 'Modify'
    Set-V3PostverifyStage $evidenceDir 'PAYLOAD_ACL'
    Assert-Acl (OrdinaryPath $payload $true) $true 'ReadAndExecute'
    foreach ($folder in @('candidate','baseline')) {
        Assert-Acl (OrdinaryPath (Join-Path $payload $folder) $true) $false 'ReadAndExecute'
    }
    Set-V3PostverifyStage $evidenceDir 'PAYLOAD_INVENTORY'
    $expectedPayload = if ($Mode -ceq 'Coordinated') {
        @(@('candidate','baseline','transfer_benchmark.py','hosted_coordinated_cancel_child.py',
           'hosted_transfer_child.py','transfer_buffer_profile.py','hosted_coordinated_cancel_gate.py',
           'coordinated_cancel_protocol.py') | Sort-Object)
    } else {
        @(@('candidate','baseline','transfer_benchmark.py','hosted_profile_cancel_child.py',
           'hosted_transfer_child.py','transfer_buffer_profile.py','hosted_profile_cancel_v3_gate.py') | Sort-Object)
    }
    $actualPayload = @(Get-ChildItem -LiteralPath $payload -Force | ForEach-Object Name | Sort-Object)
    if (Compare-Object $expectedPayload $actualPayload -CaseSensitive) { throw 'Unexpected payload inventory' }
    Set-V3PostverifyStage $evidenceDir 'PAYLOAD_HASH'
    for ($i=0; $i -lt $paths.Count; $i++) {
        Assert-Acl (ExactFile $paths[$i]) $false 'ReadAndExecute'
        if ((Get-FileHash -LiteralPath $paths[$i] -Algorithm SHA256).Hash -ine $sourceHashes[$i] -or
            (Get-FileHash -LiteralPath (ExactFile $sources[$i]) -Algorithm SHA256).Hash -ine $sourceHashes[$i]) {
            throw 'Staged payload changed'
        }
    }
    Set-V3PostverifyStage $evidenceDir 'EXE_INVENTORY'
    foreach ($i in @(0,1)) {
        $folder = [IO.Path]::GetDirectoryName($paths[$i])
        $entries = @(Get-ChildItem -LiteralPath $folder -Force | ForEach-Object Name)
        if ($entries.Count -ne 1 -or $entries[0] -cne [IO.Path]::GetFileName($paths[$i])) { throw 'Unexpected executable inventory' }
    }
    Set-V3PostverifyStage $evidenceDir 'PYTHON_HASH'
    if ((Get-FileHash -LiteralPath $pythonExe -Algorithm SHA256).Hash -ine $PythonSha) { throw 'Pinned Python changed' }
    # Successful four-arm driver cleans each exact owned trial; only a
    # single session of fixed synthetic manifest/result/log files may remain.
    Set-V3PostverifyStage $evidenceDir 'WORK_ROOT'
    $sessions = @(Get-ChildItem -LiteralPath (Join-Path $stage 'work') -Force)
    if ($sessions.Count -ne 1 -or $sessions[0].Name -cnotmatch '^arke-transfer-bench-[a-z0-9_]{8,32}$') { throw 'Unexpected final work inventory' }
    $session = OrdinaryPath $sessions[0].FullName $true
    Set-V3PostverifyStage $evidenceDir 'SESSION_ROSTER'
    $entries = @(Get-ChildItem -LiteralPath $session -Force)
    if ($entries.Count -ne 7) { throw 'Unexpected final session inventory' }
    $fixed = @('profile-manifest.json','profile-results.jsonl','profile-summary.json')
    foreach ($name in $fixed) {
        if (@($entries | Where-Object Name -ceq $name).Count -ne 1) { throw 'Final session metadata missing' }
    }
    $logs = @($entries | Where-Object { $_.Name -cmatch '^trial-[0-9a-f]{32}\.log$' })
    if ($logs.Count -ne 4) { throw 'Final session log roster rejected' }
    Set-V3PostverifyStage $evidenceDir 'SESSION_SIZE'
    foreach ($entry in $entries) {
        $null = ExactFile $entry.FullName
        $limit = if ($entry.Name -cin $fixed) { 1MB } else { 8MB }
        if ($entry.Length -gt $limit) { throw 'Session file exceeds bound' }
    }
    Set-V3PostverifyStage $evidenceDir 'OUT_ROSTER'
    $actualOut = @(Get-ChildItem -LiteralPath (Join-Path $stage 'out') -Force | ForEach-Object Name | Sort-Object)
    if (Compare-Object @('diagnostics.json','private-report.json','standard-status.txt') $actualOut -CaseSensitive) {
        throw 'Unexpected child report inventory'
    }
    Set-V3PostverifyStage $evidenceDir 'POSTVERIFY_COMPLETE'
}
