# Copyright (C) 2026 Arke-Priest contributors
# SPDX-License-Identifier: AGPL-3.0-only
# Independent of Arke.exe. Never run on another account's behalf.
[CmdletBinding()]
param(
    [ValidateSet('Capture','Plan','Restore')][string]$Action = 'Plan',
    [ValidateSet('User','Machine')][string]$Scope = 'User',
    [Parameter(Mandatory=$true)][string]$SnapshotPath,
    [string]$ExePath,
    # A synthetic registry file for tests only; cannot reach the real registry.
    [string]$FixturePath,
    # Only the exact running Arke process which invoked this script may use this internal option.
    [int]$ManagedAppPid = 0
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$classes = 'Software\Classes'
$com = '{8F3B6C21-4E7A-4D2B-9C5E-A1D04F7E3340}'
$wine = '{52205fd8-5dfb-447d-801a-d0b52f2e83e1}'
$stock = '{11dbb47c-a525-400b-9e80-a54615a090c0}'
$homes = @('{679f85cb-0220-4080-b29b-5540cc05aab6}', '{f874310e-b6b7-47dc-bc84-b9e6b38f5903}', '{20D04FE0-3AEA-1069-A2D8-08002B30309D}')
function Raw-Sz([string]$Text) {
    [pscustomobject]@{kind=1; data=[BitConverter]::ToString([Text.Encoding]::Unicode.GetBytes($Text + [char]0)).Replace('-','').ToLowerInvariant()}
}
function Raw-Dword([uint32]$Number) {
    [pscustomobject]@{kind=4; data=[BitConverter]::ToString([BitConverter]::GetBytes($Number)).Replace('-','').ToLowerInvariant()}
}
function Equal-Raw($a,$b) {
    if ($null -eq $a -or $null -eq $b) { return ($null -eq $a -and $null -eq $b) }
    return ([uint32]$a.kind -eq [uint32]$b.kind -and [string]$a.data -ieq [string]$b.data)
}
function Validate-Raw($value) {
    if ($null -eq $value) { return }
    if ($value.kind -isnot [int] -and $value.kind -isnot [long] -and $value.kind -isnot [uint32]) { throw 'Invalid raw registry type' }
    if ($value.kind -lt 0 -or $value.kind -gt [uint32]::MaxValue -or $value.data -isnot [string] -or
        $value.data.Length -gt 2097152 -or $value.data -notmatch '^(?:[0-9a-fA-F]{2})*$') { throw 'Invalid raw registry bytes' }
}
function New-Spec([string]$Key,[string]$Name,[object[]]$Expected) {
    [pscustomobject]@{key=$Key; name=$Name; expected=@($Expected)}
}
function Specs([string]$Path) {
    # Validate Windows path without invoking it. UNC/device paths are deliberately refused.
    if ($Path -notmatch '^[a-zA-Z]:\\[^"\x00]+\.exe$' -or $Path -match '(^|\\)\.\.(\\|$)') {
        throw 'Provide exact absolute Windows path to the integrated Arke executable'
    }
    if (($Path -split '\\')[-1] -notmatch '^(?i:arke(?:-[^"\\]+)?\.exe)$' -or ($Path -split '\\')[-1] -ieq 'arke-indexd.exe') {
        throw 'The recovery path must name Arke, not another executable'
    }
    $q = '"' + $Path + '"'
    if ($Scope -eq 'Machine') {
        New-Spec "$classes\CLSID\$com\LocalServer32" '' @((Raw-Sz $q))
        New-Spec "$classes\CLSID\$com" 'RegisteredBy' @((Raw-Sz 'Open folders in Arke'))
        New-Spec "$classes\CLSID\$com" 'AppID' @((Raw-Sz $com))
        New-Spec "$classes\CLSID\$com" '' @((Raw-Sz 'Arke'))
        New-Spec "$classes\AppID\$com" 'RunAs' @((Raw-Sz 'Interactive User'))
        return
    }
    foreach ($verb in @('open','explore','opennewwindow')) {
        $k = "$classes\Folder\shell\$verb\command"
        $suffix = if ($verb -eq 'opennewwindow') {' --new-window "%1"'} else {' "%1"'}
        New-Spec $k '' @((Raw-Sz ($q + $suffix)))
        New-Spec $k DelegateExecute @((Raw-Sz ''),(Raw-Sz $com))
    }
    $k = "$classes\CLSID\$wine\shell\opennewwindow\command"
    New-Spec $k '' @((Raw-Sz ($q + ' --home')))
    New-Spec $k DelegateExecute @((Raw-Sz ''))
    foreach ($h in $homes) {
        $k = "$classes\CLSID\$h\shell\opennewwindow"
        New-Spec $k LaunchExplorerFlags @((Raw-Dword 1))
        New-Spec $k OnlyInBrowserWindow @((Raw-Sz ''))
        New-Spec $k MultiSelectModel @((Raw-Sz 'Document'))
        New-Spec "$k\command" DelegateExecute @((Raw-Sz $stock))
    }
    # COM server last, after all verbs that might name it.
    New-Spec "$classes\CLSID\$com\LocalServer32" '' @((Raw-Sz $q))
}
function All-Keys($specs) {
    $keys = @{}
    foreach ($spec in $specs) {
        $k = $spec.key
        while ($k.Length -gt $classes.Length) {
            $keys[$k] = $true
            $k = $k.Substring(0,$k.LastIndexOf('\'))
        }
    }
    @($keys.Keys | Sort-Object { -($_.Split('\').Length) }, { $_ })
}
function Read-Json([string]$Path) {
    $f = Get-Item -LiteralPath $Path
    if ($f.Length -gt 16777216) { throw 'Registry snapshot/fixture exceeds size limit' }
    Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
}
function Write-NewJson([string]$Path,$Object) {
    # CreateNew is intentional: never overwrite or erase the original baseline.
    $data = [Text.UTF8Encoding]::new($false).GetBytes(($Object | ConvertTo-Json -Depth 12))
    $stream = [IO.File]::Open([IO.Path]::GetFullPath($Path), [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $stream.Write($data,0,$data.Length); $stream.Flush($true) } finally { $stream.Dispose() }
}
$fixture = $null
if ($FixturePath) {
    if ([IO.Path]::GetFullPath($FixturePath) -eq [IO.Path]::GetFullPath($SnapshotPath)) { throw 'Fixture and snapshot must be separate' }
    $fixture = Read-Json $FixturePath
    $hostId = [string]$fixture.host
    $userId = [string]$fixture.user
} else {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'Real recovery is Windows only' }
    if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) { throw 'Use native 64-bit Windows PowerShell' }
    $hostId = [Environment]::MachineName
    $userId = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ($Scope -eq 'User' -and ([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Per-user pilot recovery must run in the original non-elevated user session'
    }
    # This protects live testing and normal restore from a resident Win+E hook/re-apply race.
    if ($Action -eq 'Restore' -and $ManagedAppPid -eq 0 -and @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match '^arke(?:-|$)' -and $_.ProcessName -ine 'arke-indexd' }).Count -gt 0) {
        throw 'Arke processes are running. Quit Arke and disable its autostart before recovery.'
    }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.ComponentModel;
namespace ArkeRecovery {
    public sealed class Raw {
        public uint Kind;
        public byte[] Data;
    }
    public static class Registry {
        const int Missing = 2, PathMissing = 3, Read = 0x20019, Write = 0x20006;
        static IntPtr Root(bool machine) { return new IntPtr(unchecked((int)(machine ? 0x80000002u : 0x80000001u))); }
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegOpenKeyExW(IntPtr root, string key, uint options, int access, out IntPtr handle);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegQueryValueExW(IntPtr key, string name, IntPtr reserved, out uint kind, [Out] byte[] data, ref uint size);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegSetValueExW(IntPtr key,string name,uint reserved,uint kind,byte[] data,uint size);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegCreateKeyExW(IntPtr root,string key,uint reserved,string cls,uint options,int access,IntPtr security,out IntPtr handle,out uint disposition);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegDeleteValueW(IntPtr key,string name);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegQueryInfoKeyW(IntPtr key,IntPtr cls,IntPtr clsSize,IntPtr reserved,out uint subkeys,IntPtr maxSubkey,IntPtr maxClass,out uint values,IntPtr maxValueName,IntPtr maxValue,IntPtr security,IntPtr time);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegDeleteKeyW(IntPtr root,string key);
        [DllImport("advapi32.dll")]
        static extern int RegCloseKey(IntPtr key);
        static void Check(int c) { if (c != 0) throw new Win32Exception(c); }
        static bool Absent(int c) { return c == Missing || c == PathMissing; }
        static IntPtr Open(bool machine,string key,int access) {
            IntPtr h; int c=RegOpenKeyExW(Root(machine),key,0,access,out h);
            if (Absent(c)) return IntPtr.Zero; Check(c); return h;
        }
        public static bool Exists(bool machine,string key) {
            IntPtr h=Open(machine,key,Read); if(h==IntPtr.Zero)return false;
            RegCloseKey(h);return true;
        }
        public static Raw Get(bool machine,string key,string name) {
            IntPtr h=Open(machine,key,Read); if(h==IntPtr.Zero)return null;
            try {
                uint kind,size=0; int c=RegQueryValueExW(h,name,IntPtr.Zero,out kind,null,ref size);
                if(Absent(c))return null; Check(c);
                if(size>1048576)throw new InvalidOperationException("Registry value exceeds size limit");
                byte[] bytes=new byte[(int)size];
                Check(RegQueryValueExW(h,name,IntPtr.Zero,out kind,bytes,ref size));
                Array.Resize(ref bytes,(int)size);
                return new Raw { Kind=kind,Data=bytes };
            } finally {RegCloseKey(h);}
        }
        public static void Set(bool machine,string key,string name,uint kind,byte[] bytes) {
            IntPtr h; uint disposition;
            Check(RegCreateKeyExW(Root(machine),key,0,null,0,Read|Write,IntPtr.Zero,out h,out disposition));
            try {Check(RegSetValueExW(h,name,0,kind,bytes,(uint)bytes.Length));}
            finally {RegCloseKey(h);}
        }
        public static void DeleteValue(bool machine,string key,string name) {
            IntPtr h=Open(machine,key,Write);if(h==IntPtr.Zero)return;
            try {int c=RegDeleteValueW(h,name);if(!Absent(c))Check(c);}
            finally {RegCloseKey(h);}
        }
        public static bool DeleteIfEmpty(bool machine,string key) {
            IntPtr h=Open(machine,key,Read);if(h==IntPtr.Zero)return true;
            try {
                uint subkeys,values;
                Check(RegQueryInfoKeyW(h,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,out subkeys,IntPtr.Zero,IntPtr.Zero,out values,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero));
                if(subkeys!=0||values!=0)return false;
            } finally {RegCloseKey(h);}
            int c=RegDeleteKeyW(Root(machine),key);if(!Absent(c))Check(c);return true;
        }
    }
}
'@
}
if (-not $hostId -or -not $userId) { throw 'Machine/user identity unavailable' }
$machine = $Scope -eq 'Machine'
function Key-Exists([string]$Key) {
    if ($FixturePath) { return (@($fixture.keys) -icontains $Key) }
    [ArkeRecovery.Registry]::Exists($machine,$Key)
}
function Read-Raw([string]$Key,[string]$Name) {
    if ($FixturePath) {
        $match = @($fixture.values | Where-Object { $_.key -ieq $Key -and $_.name -ieq $Name })
        if ($match.Count -gt 1) { throw 'Duplicate fixture value' }
        if ($match.Count -eq 1) { Validate-Raw $match[0].raw; return $match[0].raw }
        return $null
    }
    $v = [ArkeRecovery.Registry]::Get($machine,$Key,$Name)
    if ($null -eq $v) { return $null }
    [pscustomobject]@{kind=$v.Kind;data=[BitConverter]::ToString($v.Data).Replace('-','').ToLowerInvariant()}
}
function Write-Raw([string]$Key,[string]$Name,$Raw) {
    if ($FixturePath) {
        $fixture.values = @($fixture.values | Where-Object { $_.key -ine $Key -or $_.name -ine $Name })
        if ($null -ne $Raw) {
            $fixture.values += [pscustomobject]@{key=$Key;name=$Name;raw=$Raw}
            $k = $Key
            while ($k.Length -gt $classes.Length) {
                if (@($fixture.keys) -inotcontains $k) { $fixture.keys += $k }
                $k = $k.Substring(0,$k.LastIndexOf('\'))
            }
        }
    } elseif ($null -eq $Raw) {
        [ArkeRecovery.Registry]::DeleteValue($machine,$Key,$Name)
    } else {
        [byte[]]$bytes = [byte[]]::new($Raw.data.Length / 2)
        for ($i=0;$i -lt $Raw.data.Length;$i+=2) { $bytes[$i/2] = [Convert]::ToByte($Raw.data.Substring($i,2),16) }
        [ArkeRecovery.Registry]::Set($machine,$Key,$Name,[uint32]$Raw.kind,$bytes)
    }
}
function Delete-Empty([string]$Key) {
    if ($FixturePath) {
        if (@($fixture.values | Where-Object key -ieq $Key).Count -or @($fixture.keys | Where-Object { $_.StartsWith($Key + '\',[StringComparison]::OrdinalIgnoreCase) }).Count) { return $false }
        $fixture.keys = @($fixture.keys | Where-Object { $_ -ine $Key }); return $true
    }
    [ArkeRecovery.Registry]::DeleteIfEmpty($machine,$Key)
}
function Matches-Expected($Spec,$Raw) {
    foreach($expected in $Spec.expected) { if (Equal-Raw $expected $Raw) { return $true } }
    return $false
}
function Looks-Integrated($Raw) {
    if ($null -eq $Raw -or $Raw.kind -ne 1) {return $false}
    try {
        [byte[]]$bytes = [byte[]]::new($Raw.data.Length / 2)
        for ($i=0;$i -lt $Raw.data.Length;$i+=2) { $bytes[$i/2] = [Convert]::ToByte($Raw.data.Substring($i,2),16) }
        $text = [Text.Encoding]::Unicode.GetString($bytes).TrimEnd([char]0)
        return ($text -match '(?i)\\arke(?:-[^"\\]+)?\.exe(?=")' -or $text -ieq $com)
    } catch {return $false}
}
if ($Action -eq 'Capture') {
    if (-not $ExePath) { throw 'Capture requires ExePath' }
    $specs = @(Specs $ExePath)
    $keys = @(All-Keys $specs)
    $entries = @(foreach($spec in $specs) {
        $prior = Read-Raw $spec.key $spec.name
        if (Looks-Integrated $prior) { throw "Existing Arke integration at $($spec.key) / $($spec.name); cannot claim an original pre-integration baseline" }
        [pscustomobject]@{key=$spec.key;name=$spec.name;prior=$prior}
    })
    $missingKeys = @($keys | Where-Object { -not (Key-Exists $_) })
    Write-NewJson $SnapshotPath ([pscustomobject]@{version=1;scope=$Scope;host=$hostId;user=$userId;exe=$ExePath;capturedUtc=[DateTime]::UtcNow.ToString('o');entries=$entries;missingKeys=$missingKeys})
    Write-Output "Captured $($entries.Count) exact registry values; baseline created without touching registry."
    exit 0
}
$snapshot = Read-Json $SnapshotPath
if ($snapshot.version -ne 1 -or $snapshot.scope -cne $Scope -or $snapshot.host -ine $hostId -or $snapshot.user -ine $userId) { throw 'Snapshot version, scope or identity does not match this session' }
if ($ExePath -and $snapshot.exe -ine $ExePath) { throw 'Executable path mismatch' }
if ($ManagedAppPid) {
    if ($FixturePath -or $Action -ne 'Restore' -or $Scope -ne 'User') { throw 'Managed restore is only for the real per-user restore initiated by Arke' }
    $ownProcess = Get-Process -Id $ManagedAppPid -ErrorAction Stop
    $parentPid = (Get-CimInstance Win32_Process -Filter ("ProcessId=" + $PID)).ParentProcessId
    if ($parentPid -ne $ManagedAppPid -or $ownProcess.Path -ine $snapshot.exe -or
        @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match '^arke(?:-|$)' -and $_.ProcessName -ine 'arke-indexd' -and $_.Id -ne $ManagedAppPid }).Count -gt 0) {
        throw 'Managed recovery requires the exact originating Arke process and no other running Arke'
    }
}

$specs = @(Specs $snapshot.exe)
$keys = @(All-Keys $specs)
if (@($snapshot.entries).Count -ne $specs.Count) { throw 'Snapshot is incomplete or contains extra entries' }
$seenMissing = @{}
foreach($key in @($snapshot.missingKeys)) {
    if ($keys -inotcontains $key -or $seenMissing.ContainsKey($key)) { throw 'Snapshot contains invalid or duplicate key' }
    $seenMissing[$key] = $true
}
$plan = @(foreach ($spec in $specs) {
    $entry = @($snapshot.entries | Where-Object { $_.key -ieq $spec.key -and $_.name -ieq $spec.name })
    if ($entry.Count -ne 1) { throw 'Snapshot contains an invalid or duplicated registry value' }
    $prior = $entry[0].prior
    Validate-Raw $prior
    if ($null -ne $prior -and $seenMissing.ContainsKey($spec.key)) { throw 'Snapshot contradicts prior key existence' }
    $now = Read-Raw $spec.key $spec.name
    $status = if(Equal-Raw $now $prior) {'same'} elseif(Matches-Expected $spec $now) {'restore'} else {'drift'}
    [pscustomobject]@{key=$spec.key;name=$spec.name;prior=$prior;observed=$now;status=$status}
})
# Any foreign change in a managed value blocks the ENTIRE initial plan. Never overwrite it.
$drift = @($plan | Where-Object status -eq 'drift')
if($drift.Count) {
    foreach($item in $drift) { Write-Warning "Unrecognized change: $($item.key) / $($item.name)" }
    throw 'Drift detected; no registry writes were attempted. Retain original snapshot and review.'
}
$changes = @($plan | Where-Object status -eq 'restore')
Write-Output "$($changes.Count) values to restore; $($plan.Count-$changes.Count) already match baseline."
if ($Action -eq 'Plan') { exit 0 }
# The installer/startup integration must honor this marker before any registry write.
# Keep it even when recovery is interrupted; never silently re-enable takeover.
$guardPath = $SnapshotPath + '.recovery-block'
if (-not (Test-Path -LiteralPath $guardPath -PathType Leaf)) {
    Write-NewJson $guardPath ([pscustomobject]@{version=1;scope=$Scope;host=$hostId;user=$userId;createdUtc=[DateTime]::UtcNow.ToString('o')})
}
# Re-read immediately before each individual write. If interrupted, the immutable snapshot
# remains and the next plan treats already restored values as same. Do not force on a conflict.
foreach ($item in $changes) {
    if (-not (Equal-Raw (Read-Raw $item.key $item.name) $item.observed)) { throw 'Concurrent registry change detected; stopped, snapshot retained' }
    Write-Raw $item.key $item.name $item.prior
    if (-not (Equal-Raw (Read-Raw $item.key $item.name) $item.prior)) { throw 'Verification failed; stopped, snapshot retained' }
}
$remaining = @()
foreach($key in $keys) {
    if ($seenMissing.ContainsKey($key) -and -not (Delete-Empty $key)) { $remaining += $key }
}
foreach($item in $plan) {
    if (-not (Equal-Raw (Read-Raw $item.key $item.name) $item.prior)) { throw 'Final verification detected drift; snapshot retained' }
}
$missingOriginalKeys = @($keys | Where-Object { -not $seenMissing.ContainsKey($_) -and -not (Key-Exists $_) })
if ($FixturePath) {
    # Synthetic backend only: serialize its state so the same CLI can be tested end-to-end.
    [IO.File]::WriteAllText([IO.Path]::GetFullPath($FixturePath),($fixture | ConvertTo-Json -Depth 12))
}
if ($remaining.Count -or $missingOriginalKeys.Count) {
    Write-Warning 'Managed values restored, but registry key shape has foreign/missing keys. Review required; no recursive deletion performed.'
    exit 3
}
Write-Output 'Verified original managed registry values and key existence. Snapshot retained. Explorer.exe untouched.'
exit 0
