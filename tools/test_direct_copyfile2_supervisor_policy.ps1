$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'direct_copyfile2_supervisor_policy.ps1')
$count = 0
function Pass([scriptblock]$Case) { & $Case; $script:count++ }
function Reject([scriptblock]$Case) {
    $threw = $false
    try { & $Case } catch { $threw = $true }
    if (!$threw) { throw 'Expected guard rejection' }
    $script:count++
}
Pass { if ((Get-DirectWaitMilliseconds 0) -ne 180000) { throw 'bad wait' } }
Pass { if ((Get-DirectWaitMilliseconds 179999) -ne 1) { throw 'bad wait' } }
Reject { Get-DirectWaitMilliseconds 180000 }
Reject { Get-DirectWaitMilliseconds -1 }
Pass { Assert-DirectPlainMetadata 'C:\scratch\owned' $true $false $true }
Reject { Assert-DirectPlainMetadata '\\host\share' $true $false $true }
Reject { Assert-DirectPlainMetadata 'C:\scratch\link' $true $true $true }
Reject { Assert-DirectPlainMetadata 'C:\scratch\file' $false $false $true }
Reject { Assert-DirectPlainMetadata 'C:\scratch\..\outside' $true $false $true }
Reject { Assert-DirectPlainMetadata 'C:\scratch\file:stream' $false $false $false }
Pass { Assert-DirectRelease $true $false 1 }
Reject { Assert-DirectRelease $false $false 1 }
Reject { Assert-DirectRelease $true $false 2 }
Reject { Assert-DirectRelease $true $true 1 }
Pass { Assert-DirectJobDrained $true 0 }
Reject { Assert-DirectJobDrained $true 1 }
Reject { Assert-DirectJobDrained $false 0 }
Pass { Assert-DirectAccountParameters 'ArkeDirect_012345678' 'Disposable direct CopyFile2 test' }
Pass { Assert-DirectAccountParameters 'ArkeDirect_012345678' ('a' * 48) }
Reject { Assert-DirectAccountParameters 'ArkeDirect_012345678' ('a' * 49) }
Reject { Assert-DirectAccountParameters 'ArkeDirect_0123456789' 'valid' }
Reject { Assert-DirectAccountParameters 'ArkeDirect_01234567X' 'valid' }
Reject { Assert-DirectAccountParameters '' 'valid' }
Reject { Assert-DirectAccountParameters 'ArkeDirect_012345678' '' }
"$count pure supervisor policy cases passed"
