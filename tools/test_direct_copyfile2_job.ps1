# Managed-only tests. Never instantiate the Windows job or call any native API.
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $PSScriptRoot 'direct_copyfile2_job.cs') | Out-Null
$flags = [Reflection.BindingFlags]::NonPublic
$limits = [ArkeDirectJob].GetNestedType('ExtendedLimits',$flags)
$accounting = [ArkeDirectJob].GetNestedType('Accounting',$flags)
if ([Runtime.InteropServices.Marshal]::SizeOf([Activator]::CreateInstance($limits)) -ne 144 -or
    [Runtime.InteropServices.Marshal]::SizeOf([Activator]::CreateInstance($accounting)) -ne 48) { throw 'Managed job ABI mismatch' }
function Reader([string]$Text) {
    $bytes = [Text.Encoding]::UTF8.GetBytes($Text)
    return [IO.StreamReader]::new([IO.MemoryStream]::new($bytes))
}
$good = Reader '1234'
try { if ([ArkeDirectJob]::ReadBounded($good,4).GetAwaiter().GetResult() -cne '1234') { throw 'bounded reader mismatch' } } finally { $good.Dispose() }
$bad = Reader '12345'
$rejected = $false
try { $null = [ArkeDirectJob]::ReadBounded($bad,4).GetAwaiter().GetResult() } catch { $rejected=$true } finally { $bad.Dispose() }
if (!$rejected) { throw 'oversize reader accepted' }
'3 managed job ABI and output-bound cases passed'
