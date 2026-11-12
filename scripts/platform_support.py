"""Platform adapter for harness helpers.

Callers use these functions instead of POSIX- or Windows-only modules, so the
same helpers run on Linux, WSL, macOS and native Windows.
"""
from contextlib import contextmanager
import locale
import os
import shutil
import subprocess
import sys


def python3_usable():
    """Whether the documented ``python3`` command runs a Python 3 interpreter.

    On Windows ``python3`` may resolve to the Microsoft Store placeholder, which
    exits without output. Harness commands then use ``sys.executable`` instead.
    """
    path = shutil.which('python3')
    if path is None:
        return False
    try:
        result = subprocess.run([path, '-c', 'import sys; print(sys.version_info[0])'],
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == '3'

def utf8_entry():
    """Run the current entry script in Python UTF-8 mode.

    Harness files, Git output and adapter data are UTF-8. Without UTF-8 mode,
    Windows decodes them with the ANSI code page (for example GBK). Python 3.15
    enables this mode by default (PEP 686); earlier versions re-run once here.
    Only the flag changes: the environment passed to member commands is untouched.
    """
    if sys.flags.utf8_mode or locale.getencoding().lower().replace('-', '') == 'utf8':
        return
    raise SystemExit(subprocess.call([sys.executable, '-X', 'utf8', *sys.orig_argv[1:]]))


PYTHON = [sys.executable, '-X', 'utf8']
"""Command prefix for harness-owned Python child processes."""


if os.name == 'nt':
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class _Overlapped(ctypes.Structure):
        _fields_ = [('Internal', ctypes.c_void_p), ('InternalHigh', ctypes.c_void_p),
                    ('Offset', wintypes.DWORD), ('OffsetHigh', wintypes.DWORD), ('hEvent', wintypes.HANDLE)]

    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _kernel32.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.DWORD, ctypes.POINTER(_Overlapped)]
    _kernel32.LockFileEx.restype = wintypes.BOOL
    _kernel32.UnlockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                       ctypes.POINTER(_Overlapped)]
    _kernel32.UnlockFileEx.restype = wintypes.BOOL
    _EXCLUSIVE, _FAIL_IMMEDIATELY, _LOCK_VIOLATION = 0x2, 0x1, 33

    def _acquire(stream, shared, blocking):
        flags = (0 if shared else _EXCLUSIVE) | (0 if blocking else _FAIL_IMMEDIATELY)
        handle = msvcrt.get_osfhandle(stream.fileno())
        if not _kernel32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(_Overlapped())):
            error = ctypes.get_last_error()
            if error == _LOCK_VIOLATION:
                raise BlockingIOError(error, 'lock is held by another process')
            raise ctypes.WinError(error)

    def _release(stream):
        _kernel32.UnlockFileEx(msvcrt.get_osfhandle(stream.fileno()), 0, 1, 0, ctypes.byref(_Overlapped()))
else:
    import fcntl

    def _acquire(stream, shared, blocking):
        fcntl.flock(stream.fileno(), (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (0 if blocking else fcntl.LOCK_NB))

    def _release(stream):
        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def replace_file(source, target, attempts=40, delay=0.05):
    """Atomically replace ``target`` with ``source``.

    Windows refuses the replacement while another process has the target open,
    for example a status reader. Retry briefly there instead of failing a write.
    """
    import time
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != 'nt' or attempt == attempts - 1:
                raise
            time.sleep(delay)


@contextmanager
def file_lock(path, *, shared=False, blocking=True):
    """Hold an advisory lock on a dedicated lock file for the block.

    Raises BlockingIOError when ``blocking`` is false and another holder
    conflicts. The lock file is opened for append and never truncated.
    """
    with open(path, 'a', encoding='utf-8') as stream:
        _acquire(stream, shared, blocking)
        try:
            yield stream
        finally:
            _release(stream)
