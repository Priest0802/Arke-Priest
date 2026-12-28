// Disposable runner process scope only. No privilege or security policy changes.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

public sealed class ArkeDirectJob : IDisposable {
    [StructLayout(LayoutKind.Sequential)]
    struct BasicLimits {
        public long ProcessTime, JobTime;
        public uint Flags;
        public UIntPtr MinimumWorkingSet, MaximumWorkingSet;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct IoCounters {
        public ulong ReadOperations, WriteOperations, OtherOperations;
        public ulong ReadBytes, WriteBytes, OtherBytes;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct ExtendedLimits {
        public BasicLimits Basic;
        public IoCounters Io;
        public UIntPtr ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Accounting {
        public long TotalUser, TotalKernel, PeriodUser, PeriodKernel;
        public uint Faults, TotalProcesses, ActiveProcesses, TerminatedProcesses;
    }
    const uint KillOnClose = 0x2000;
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, ExactSpelling = true)]
    static extern SafeFileHandle CreateJobObjectW(IntPtr security, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    static extern bool SetInformationJobObject(SafeFileHandle job, int cls, ref ExtendedLimits info, uint size);
    [DllImport("kernel32.dll", SetLastError = true, EntryPoint = "QueryInformationJobObject")]
    [return: MarshalAs(UnmanagedType.Bool)]
    static extern bool QueryLimits(SafeFileHandle job, int cls, out ExtendedLimits info, uint size, IntPtr returned);
    [DllImport("kernel32.dll", SetLastError = true, EntryPoint = "QueryInformationJobObject")]
    [return: MarshalAs(UnmanagedType.Bool)]
    static extern bool QueryAccounting(SafeFileHandle job, int cls, out Accounting info, uint size, IntPtr returned);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    static extern bool AssignProcessToJobObject(SafeFileHandle job, IntPtr process);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    static extern bool IsProcessInJob(IntPtr process, SafeFileHandle job, [MarshalAs(UnmanagedType.Bool)] out bool result);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    static extern bool TerminateJobObject(SafeFileHandle job, uint exitCode);
    readonly SafeFileHandle handle;
    public ArkeDirectJob() {
        if (IntPtr.Size != 8 || Marshal.SizeOf<ExtendedLimits>() != 144 || Marshal.SizeOf<Accounting>() != 48)
            throw new InvalidOperationException("JOB_ABI_REJECTED");
        handle = CreateJobObjectW(IntPtr.Zero, null);
        if (handle == null || handle.IsInvalid) throw new InvalidOperationException("JOB_CREATE_REJECTED");
        try {
            ExtendedLimits limits = new ExtendedLimits();
            limits.Basic.Flags = KillOnClose;
            uint size = (uint)Marshal.SizeOf<ExtendedLimits>();
            if (!SetInformationJobObject(handle, 9, ref limits, size) ||
                !QueryLimits(handle, 9, out limits, size, IntPtr.Zero) ||
                limits.Basic.Flags != KillOnClose)
                throw new InvalidOperationException("JOB_LIMIT_REJECTED");
        } catch { handle.Dispose(); throw; }
    }
    public void Assign(Process process) {
        if (!AssignProcessToJobObject(handle, process.Handle) ||
            !IsProcessInJob(process.Handle, handle, out bool matched) || !matched)
            throw new InvalidOperationException("JOB_ASSIGN_REJECTED");
    }
    public uint ActiveProcesses() {
        if (!QueryAccounting(handle, 1, out Accounting info, (uint)Marshal.SizeOf<Accounting>(), IntPtr.Zero))
            throw new InvalidOperationException("JOB_QUERY_REJECTED");
        return info.ActiveProcesses;
    }
    public void Terminate() {
        if (!TerminateJobObject(handle, 1)) throw new InvalidOperationException("JOB_TERMINATE_REJECTED");
    }
    public void Dispose() { handle.Dispose(); }
    public static async Task<string> ReadBounded(StreamReader reader, int limit) {
        if (limit <= 0 || limit > 8192) throw new InvalidOperationException("OUTPUT_LIMIT_REJECTED");
        char[] buffer = new char[limit + 1];
        int total = 0;
        while (total <= limit) {
            int count = await reader.ReadAsync(buffer, total, buffer.Length - total).ConfigureAwait(false);
            if (count == 0) return new string(buffer, 0, total);
            total += count;
        }
        throw new InvalidOperationException("OUTPUT_LIMIT_REJECTED");
    }
}
