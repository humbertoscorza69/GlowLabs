"""Windows Job Object wrapper for one job attempt.

A Job Object groups the handler process and everything it spawns. That gives:

* exact accounting for the whole tree (CPU time of all processes, including
  ones that already exited; peak committed memory of the largest process);
* one call that terminates the whole tree;
* ``KILL_ON_JOB_CLOSE``: if the worker itself dies, Windows closes the handle
  and kills the handler tree, so no orphaned work keeps running.

The handler is assigned right after it is created. A process it spawns in the
few microseconds before the assignment would not be in the job; the runner
therefore also sweeps the tree with psutil when it stops an attempt.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

_BASIC_ACCOUNTING = 1
_EXTENDED_LIMIT = 9
_KILL_ON_JOB_CLOSE = 0x2000


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


class _BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


@dataclass(frozen=True)
class JobStats:
    cpu_user_ms: int
    cpu_system_ms: int
    peak_memory_bytes: int
    total_processes: int
    active_processes: int


class JobObject:
    def __init__(self) -> None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.QueryInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k32 = k32
        self._handle = k32.CreateJobObjectW(None, None)
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedLimit()
        limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(
            self._handle, _EXTENDED_LIMIT, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def assign(self, process_handle: int) -> None:
        if not self._k32.AssignProcessToJobObject(self._handle, wintypes.HANDLE(process_handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def stats(self) -> JobStats:
        accounting = _BasicAccounting()
        limits = _ExtendedLimit()
        for info_class, target in ((_BASIC_ACCOUNTING, accounting), (_EXTENDED_LIMIT, limits)):
            if not self._k32.QueryInformationJobObject(
                self._handle, info_class, ctypes.byref(target), ctypes.sizeof(target), None
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        return JobStats(
            cpu_user_ms=accounting.TotalUserTime // 10_000,  # 100 ns units
            cpu_system_ms=accounting.TotalKernelTime // 10_000,
            peak_memory_bytes=int(limits.PeakProcessMemoryUsed),
            total_processes=int(accounting.TotalProcesses),
            active_processes=int(accounting.ActiveProcesses),
        )

    def terminate(self) -> None:
        self._k32.TerminateJobObject(self._handle, 1)

    def close(self) -> None:
        if self._handle:
            self._k32.CloseHandle(self._handle)
            self._handle = None
